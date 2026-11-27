import copy,json,tempfile,unittest
from pathlib import Path
import review_flow as f

class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.root=Path(self.temp.name)
        self.conn=f.connect(self.root/"test.sqlite")
        self.po=json.loads((Path(__file__).parent/"fixtures/po-uc1.json").read_text())
        self.obj={"invoice_number":"F202500003","issue_date":"2025-07-01","supplier":{"legal_name":"LE VENDEUR"},"currency":"EUR","po_number":"PO202525478","gross_total":"12000.00","lines":[dict(l,line_id=str(i)) for i,l in enumerate(self.po["lines"],1)]}
    def tearDown(self):
        self.conn.close();self.temp.cleanup()
    def feed(self,obj):
        p=self.root/"answer.json";p.write_text(json.dumps(obj));return f.ingest(self.conn,p,self.po,True)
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
