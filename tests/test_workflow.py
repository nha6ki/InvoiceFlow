"""Integration tests using the pinned public sample documents."""
from contextlib import closing as _resource_closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from invoiceflow import workflow
class WorkflowTests(unittest.TestCase):
    def test_public_samples(self):
        rows = workflow.audit()
        self.assertEqual(len(rows), 15)
        ordinary = [r for r in rows if r["profile"] == "EN16931" and r["type_code"] == "380"]
        self.assertEqual(len(ordinary), 6)
        self.assertEqual(sum(bool(r["po_number"]) for r in ordinary), 5)
        self.assertEqual(sum(r["lines"] for r in ordinary), 15)
        for row in ordinary:
            with self.subTest(row["file"]):
                self.assertEqual(row["missing_reference"], [])
                self.assertEqual(row["pdf_vs_xml_differences"], [])

    def test_review_then_register_then_replay(self):
        pdf = next(workflow.DATA.glob("UC1_*_EN16931_FX.pdf"))
        no_po = next(workflow.DATA.glob("UC13_F*_EN16931_FX.pdf"))
        fixtures = workflow.ROOT / "fixtures"
        match = json.loads((fixtures / "po-match.json").read_text())
        bad = json.loads((fixtures / "po-price-mismatch.json").read_text())
        with TemporaryDirectory() as directory:
            db = Path(directory) / "test.sqlite"
            variance = workflow.process(pdf, bad, db)
            self.assertEqual(variance["status"], "needs_review")
            self.assertEqual({(e["reason"], e["item"]) for e in variance["issues"]},
                             {("unit_price", "SERVICE_FOURNI1"), ("line_total", "SERVICE_FOURNI1")})
            missing = workflow.process(no_po, match, db)
            self.assertEqual(missing["status"], "needs_review")
            self.assertEqual(missing["issues"], [{"reason": "missing_po_number"}])
            self.assertEqual(workflow.process(pdf, match, db)["status"], "registered")
            self.assertEqual(workflow.process(pdf, match, db)["status"], "duplicate")
            with _resource_closing(sqlite3.connect(db)) as conn, conn:
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM registered").fetchone()[0], 1)


if __name__ == "__main__":
    unittest.main()
