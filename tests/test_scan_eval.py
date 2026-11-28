import copy
import unittest
from unittest.mock import patch
from invoiceflow import scan_eval
from invoiceflow import workflow
class EvaluationTests(unittest.TestCase):
    def test_missing_lines_and_wrong_total_are_failures(self):
        pdf=next(workflow.DATA.glob("UC1_*EN16931_FX.pdf"))
        ref=workflow.reference_invoice(pdf)
        predicted=copy.deepcopy(ref)
        self.assertEqual(scan_eval.evaluate(ref,predicted),[])
        predicted["lines"].pop()
        predicted["gross_total"]="10000"
        errors=scan_eval.evaluate(ref,predicted)
        self.assertIn("line_count",errors)
        self.assertIn("line[2].unit_price",errors)
        self.assertIn("gross_total",errors)

    def test_bad_model_schema_rejected(self):
        import io,json
        response=io.BytesIO(json.dumps({"response":"{}"}).encode())
        with patch("invoiceflow.scan_eval.urlopen",return_value=response):
            with self.assertRaises(ValueError):
                scan_eval.ollama_extract("untrusted OCR","mock","http://localhost:11434")
