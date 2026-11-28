import io,json,unittest
from unittest.mock import patch
from invoiceflow.vision_backend import ollama_extract,FIELDS

class VisionTests(unittest.TestCase):
    def test_images_sent_without_ocr_or_reference(self):
        obj={k:None for k in FIELDS}
        obj["lines"]=[]
        stream=json.dumps({"done":True,"response":json.dumps(obj)}).encode()
        with patch("invoiceflow.vision_backend.urlopen",return_value=io.BytesIO(stream)) as mock:
            self.assertEqual(ollama_extract("DO_NOT_INCLUDE","mock","http://local",images=["PNG_BASE64"],think=False),obj)
            body=json.loads(mock.call_args.args[0].data)
            self.assertEqual(body["images"],["PNG_BASE64"])
            self.assertNotIn("DO_NOT_INCLUDE",body["prompt"])
            self.assertFalse(body["think"])

    def test_description_mode_requests_and_retains_separate_fields(self):
        obj = dict.fromkeys(FIELDS)
        obj["lines"] = [{"line_id": "1", "item": "LIVRE-JOUET", "description": "Exemple",
                         "quantity": "2", "unit_price": "1.00", "line_total": "2.00"}]
        stream = json.dumps({"done": True, "response": json.dumps(obj)}).encode()
        with patch("invoiceflow.vision_backend.urlopen", return_value=io.BytesIO(stream)) as mock:
            result = ollama_extract("DO_NOT_INCLUDE", "mock", "http://local",
                                    images=["PNG_BASE64"], separate_description=True)
            body = json.loads(mock.call_args.args[0].data)
        self.assertIn("array of line_id, item, description", body["prompt"])
        self.assertNotIn("DO_NOT_INCLUDE", body["prompt"])
        self.assertEqual(result["lines"], obj["lines"])

        del obj["lines"][0]["description"]
        stream = json.dumps({"done": True, "response": json.dumps(obj)}).encode()
        with patch("invoiceflow.vision_backend.urlopen", return_value=io.BytesIO(stream)):
            with self.assertRaisesRegex(ValueError, "missing keys"):
                ollama_extract("", "mock", "http://local", images=["PNG_BASE64"],
                               separate_description=True)

    def test_explicit_net_line_total_only_changes_prompt_when_enabled(self):
        obj = dict.fromkeys(FIELDS)
        obj["lines"] = []
        stream = json.dumps({"done": True, "response": json.dumps(obj)}).encode()
        prompts = []
        for enabled in (False, True):
            with patch("invoiceflow.vision_backend.urlopen", return_value=io.BytesIO(stream)) as mock:
                self.assertEqual(
                    ollama_extract("", "mock", "http://local", images=["PNG_BASE64"],
                                   explicit_net_line_total=enabled), obj)
                prompts.append(json.loads(mock.call_args.args[0].data)["prompt"])
        self.assertNotIn("HT (before tax)", prompts[0])
        self.assertIn("HT (before tax) and TTC (including tax)", prompts[1])
        self.assertIn("gross_total still means", prompts[1])
