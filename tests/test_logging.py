import io,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from invoiceflow import scan_eval
class StreamingTests(unittest.TestCase):
    def test_success_and_metrics(self):
        obj={k:None for k in scan_eval.FIELDS}
        obj["lines"]=[]
        payload=json.dumps(obj)
        chunks=[{"response":payload[:10],"done":False},
                {"response":payload[10:],"done":True,"done_reason":"stop","eval_count":10}]
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/"response.stream.jsonl"
            with patch("invoiceflow.scan_eval.urlopen",return_value=io.BytesIO(("\n".join(map(json.dumps,chunks))+"\n").encode())) as request:
                self.assertEqual(scan_eval.ollama_extract("OCR","mock","http://localhost",think=False,raw_path=path),obj)
                body=json.loads(request.call_args.args[0].data)
                self.assertFalse(body["think"])
                self.assertTrue(body["stream"])
            self.assertEqual(len(path.read_text().splitlines()),2)
            self.assertEqual(json.loads(path.with_suffix(".metrics.json").read_text())["eval_count"],10)

    def test_truncation_rejected(self):
        chunks=[{"response":"{}", "done":True, "done_reason":"length"}]
        with patch("invoiceflow.scan_eval.urlopen",return_value=io.BytesIO(json.dumps(chunks[0]).encode())):
            with self.assertRaisesRegex(ValueError,"truncated"):
                scan_eval.ollama_extract("OCR","mock","http://localhost")

    def test_server_error_visible(self):
        with patch("invoiceflow.scan_eval.urlopen",return_value=io.BytesIO(b'{"error":"out of memory"}\n')):
            with self.assertRaisesRegex(RuntimeError,"out of memory"):
                scan_eval.ollama_extract("OCR","mock","http://localhost")
