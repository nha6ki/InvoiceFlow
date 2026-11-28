import copy,json,tempfile,unittest
from pathlib import Path
from invoiceflow import review_flow as f
class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.root=Path(self.temp.name)
        self.conn=f.connect(self.root/"test.sqlite")
        self.po=json.loads((Path(__file__).resolve().parents[1]/"fixtures/po-uc1.json").read_text())
        self.obj={"invoice_number":"F202500003","issue_date":"2025-07-01","supplier":{"legal_name":"LE VENDEUR"},"currency":"EUR","po_number":"PO202525478","gross_total":"12000.00","lines":[dict(l,line_id=str(i)) for i,l in enumerate(self.po["lines"],1)]}
    def tearDown(self):
        self.conn.close();self.temp.cleanup()
    def feed(self,obj):
        p=self.root/"answer.json";p.write_text(json.dumps(obj));return f.ingest(self.conn,p,self.po,True)
    def test_different_ingestion_settings_require_explicit_draft_replacement(self):
        first = self.feed(self.obj)
        path = self.root / "answer.json"
        po = {**self.po, "gross_total": "999"}
        with self.assertRaisesRegex(ValueError, "different PO snapshot"):
            f.ingest(self.conn, path, po, True)
        with self.assertRaisesRegex(ValueError, "decimal setting"):
            f.ingest(self.conn, path, self.po, False)
        updated = f.ingest(self.conn, path, po, False, replace_draft_context=True)
        self.assertEqual(updated["id"], first["id"])
        self.assertEqual(updated["status"], "needs_review")
        event = self.conn.execute("SELECT payload FROM events WHERE action='replace_context'").fetchone()
        self.assertEqual(json.loads(event["payload"])["previous_po"], self.po)
        self.assertEqual(json.loads(self.conn.execute("SELECT raw FROM reviews").fetchone()[0]), self.obj)
        self.assertTrue(f.ingest(self.conn, path, po, False)["reused"])

    def test_approved_context_cannot_be_replaced(self):
        ident = self.feed(self.obj)["id"]
        f.approve(self.conn, ident, "tester", "Checked")
        with self.assertRaisesRegex(ValueError, "is registered"):
            f.ingest(self.conn, self.root / "answer.json", self.po, False, replace_draft_context=True)

    def test_malformed_lines_remain_reviewable_without_rewriting_source(self):
        for bad in (None, 42, {"item": "not_an_array"}, [None]):
            with self.subTest(lines=bad):
                result = self.feed({**self.obj, "lines": bad})
                self.assertEqual(result["status"], "needs_review")
                stored = self.conn.execute("SELECT raw FROM reviews WHERE id=?", (result["id"],)).fetchone()[0]
                self.assertEqual(json.loads(stored)["lines"], bad)

    def test_approval_and_replay(self):
        r=self.feed(self.obj)
        self.assertEqual(r["status"],"ready_for_approval")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM ledger").fetchone()[0],0)
        self.assertEqual(f.approve(self.conn,r["id"],"tester","Checked original")["status"],"registered")
        self.assertTrue(self.feed(self.obj)["reused"])
        self.assertTrue(f.approve(self.conn,r["id"],"tester","Retry")["reused"])
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM ledger").fetchone()[0],1)
    def test_correction_and_original_preserved(self):
        self.obj["lines"][0]["unit_price"]="4"
        r=self.feed(self.obj)
        self.assertEqual(r["status"],"needs_review")
        self.assertEqual(f.approve(self.conn,r["id"],"tester","Checked")["status"],"needs_review")
        fixed,_=f.normalize(self.obj,True);fixed["lines"][0]["unit_price"]="40"
        self.assertEqual(f.approve(self.conn,r["id"],"tester","Corrected from source PDF",fixed)["status"],"registered")
        row=self.conn.execute("SELECT raw FROM reviews").fetchone()
        self.assertEqual(json.loads(row[0])["lines"][0]["unit_price"],"4")
    def test_missing_po_and_invalid_number_block(self):
        self.obj["po_number"]=None;self.obj["lines"][0]["quantity"]="unknown"
        r=self.feed(self.obj); self.assertEqual(r["status"],"needs_review")
        self.assertEqual(f.approve(self.conn,r["id"],"tester","Check")["status"],"needs_review")
    def test_duplicate_number_different_payload(self):
        r=self.feed(self.obj);f.approve(self.conn,r["id"],"tester","Check")
        self.obj["additional_model_field"]="different payload"
        r=self.feed(self.obj)
        self.assertEqual(f.approve(self.conn,r["id"],"tester","Check")["status"],"duplicate_invoice")
    def test_comma_no_name_truncation(self):
        self.obj["lines"][0]["unit_price"]="40,00"
        self.obj["lines"][0]["item"]="REAL - NAME"
        obj,changes=f.normalize(self.obj,True)
        self.assertEqual(obj["lines"][0]["unit_price"],"40.00")
        self.assertEqual(obj["lines"][0]["item"],"REAL - NAME")
        self.assertEqual(self.obj["lines"][0]["unit_price"],"40,00")

    def test_gross_mismatch_blocked(self):
        self.obj["gross_total"]="12001"
        r=self.feed(self.obj)
        self.assertIn("gross_total",[i["field"] for i in r["issues"]])
        self.assertEqual(f.approve(self.conn,r["id"],"tester","Check")["status"],"needs_review")

    def test_tax_inclusive_line_amount_requires_review_even_with_correct_item(self):
        path = Path(__file__).resolve().parents[1] / "fixtures/amount-review/UC1_F202500003_00-INV_20250701_EN16931_FX.json"
        r = f.ingest(self.conn, path, self.po, False)
        blocked = f.approve(self.conn, r["id"], "tester", "Check")
        self.assertEqual(blocked["status"], "needs_review")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM ledger").fetchone()[0], 0)
        issue = next(i for i in blocked["issues"] if i["reason"] == "arithmetic_mismatch")
        self.assertEqual(issue["field"], "line[1].line_total")
        self.assertEqual((issue["expected"], issue["actual"], issue["difference"]),
                         ("8000", "9600.00", "1600.00"))

        fixed = json.loads(path.read_text())
        fixed["lines"][0]["line_total"] = "8000.00"
        self.assertFalse(f.assess(self.conn, fixed, self.po)["issues"])
        approved = f.approve(self.conn, r["id"], "tester", "Checked PDF net amount", fixed)
        self.assertEqual(approved["status"], "registered")
        event = self.conn.execute("SELECT payload FROM events WHERE action='approve'").fetchone()
        audit = json.loads(event[0])
        self.assertEqual(audit["before"]["lines"][0]["line_total"], "9600.00")
        self.assertEqual(audit["after"]["lines"][0]["line_total"], "8000.00")
