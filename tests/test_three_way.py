import copy
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import tempfile
import unittest

from invoiceflow import review_flow as flow
from invoiceflow import review_ui
from invoiceflow import three_way
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


class ThreeWayTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.db = Path(directory) / "review.sqlite"
        self.conn = self.enterContext(closing(flow.connect(self.db)))
        self.po = json.loads((FIXTURES / "po-three-way.json").read_text())

    def receive(self, name):
        receipt = json.loads((FIXTURES / "three-way" / name).read_text())
        return three_way.add_receipt(self.conn, self.po, receipt, flow.num, flow.now)

    def ingest(self, name):
        return flow.ingest(self.conn, FIXTURES / "three-way" / name, self.po, False)["id"]

    def test_hold_then_approve_and_keep_evidence(self):
        self.receive("receipt-1.json")
        first = self.ingest("invoice-1.json")
        self.assertEqual(flow.approve(self.conn, first, "tester", "PDF checked", confirmed_gross_total="400")["status"], "registered")
        second = self.ingest("invoice-2.json")
        blocked = flow.approve(self.conn, second, "tester", "PDF checked")
        self.assertEqual(blocked["status"], "needs_review")
        self.assertEqual(blocked["reconciliation"][0]["excess"], "10")
        self.assertEqual(review_ui.detail(self.conn, second)["reconciliation"][0]["available"], "20")
        self.receive("receipt-2.json")
        draft = review_ui.detail(self.conn, second)
        self.assertEqual(draft["status"], "ready_for_approval")
        self.assertEqual(review_ui.list_reviews(self.conn)[0]["status"], draft["status"])
        self.assertEqual(self.conn.execute("SELECT status FROM reviews WHERE id=?", (second,)).fetchone()[0], "needs_review")
        self.assertEqual(flow.approve(self.conn, second, "tester", "Receipt checked", confirmed_gross_total="300.00")["status"], "registered")
        self.assertTrue(flow.approve(self.conn, second, "tester", "Retry")["reused"])
        quantities = review_ui.detail(self.conn, second)["reconciliation"][0]
        self.assertEqual(quantities["receipt_ids"], ["RCPT-001", "RCPT-002"])
        self.assertEqual(quantities["prior_invoices"], ["DEMO-INV-001"])

    def test_edit_cannot_reuse_confirmation_for_previous_amount(self):
        self.receive("receipt-1.json")
        ident = self.ingest("invoice-1.json")
        original = review_ui.detail(self.conn, ident)["current"]
        amended = {**original, "gross_total": "999999"}
        for confirmation in (None, "400.00", True, 999999):
            result = flow.approve(self.conn, ident, "tester", "Read the PDF", amended,
                                  confirmed_gross_total=confirmation)
            self.assertEqual(result["issues"][0]["reason"], "gross_total_confirmation_required")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM ledger").fetchone()[0], 0)
        result = flow.approve(self.conn, ident, "tester", "Read the PDF", original,
                              confirmed_gross_total="400")
        self.assertEqual(result["status"], "registered")
        approval = review_ui.detail(self.conn, ident)["events"][-1]
        self.assertEqual(approval["payload"]["gross_total_confirmation"], {
            "method": "reviewer_attestation", "amount": "400.00", "currency": "EUR",
        })

    def test_receipt_replay_and_conflict(self):
        self.assertFalse(self.receive("receipt-1.json")["reused"])
        self.assertTrue(self.receive("receipt-1.json")["reused"])
        with self.assertRaisesRegex(ValueError, "different quantities"):
            three_way.add_receipt(self.conn, self.po, {
                "receipt_id": "RCPT-001", "lines": [{"item": "WIDGET-A", "quantity": "61"}],
            }, flow.num, flow.now)
        changed = copy.deepcopy(self.po)
        changed["lines"][0]["quantity"] = "101"
        with self.assertRaisesRegex(ValueError, "snapshot differs"):
            flow.ingest(self.conn, FIXTURES / "three-way/invoice-1.json", changed, False)

    def test_concurrent_approvals_share_one_balance(self):
        self.receive("receipt-1.json")
        ids = [self.ingest(name) for name in ("invoice-1.json", "invoice-2.json")]

        def approve_on_new_connection(review_id):
            with closing(flow.connect(self.db)) as conn:
                total = "400" if review_id == ids[0] else "300"
                return flow.approve(conn, review_id, "tester", "Checked",
                                    confirmed_gross_total=total)["status"]

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(pool.map(approve_on_new_connection, ids), ["registered", "needs_review"])

    def test_duplicate_invoice_does_not_use_more_balance(self):
        self.receive("receipt-1.json")
        first = self.ingest("invoice-1.json")
        self.assertEqual(flow.approve(self.conn, first, "tester", "Checked", confirmed_gross_total="400")["status"], "registered")
        second = self.ingest("invoice-2.json")
        corrected = review_ui.detail(self.conn, second)["current"]
        corrected["invoice_number"] = "DEMO-INV-001"
        result = flow.approve(self.conn, second, "tester", "Checked", corrected)
        self.assertEqual(result["status"], "duplicate_invoice")
        self.assertEqual(self.conn.execute("SELECT count(*) FROM ledger").fetchone()[0], 1)
