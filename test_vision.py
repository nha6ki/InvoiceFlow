import io,json,unittest
from unittest.mock import patch
from vision_backend import ollama_extract,FIELDS

class VisionTests(unittest.TestCase):
    def test_images_sent_without_ocr_or_reference(self):
        obj={k:None for k in FIELDS}
        obj["lines"]=[]
        stream=json.dumps({"done":True,"response":json.dumps(obj)}).encode()
        with patch("vision_backend.urlopen",return_value=io.BytesIO(stream)) as mock:
            self.assertEqual(ollama_extract("DO_NOT_INCLUDE","mock","http://local",images=["PNG_BASE64"],think=False),obj)
            body=json.loads(mock.call_args.args[0].data)
            self.assertEqual(body["images"],["PNG_BASE64"])
            self.assertNotIn("DO_NOT_INCLUDE",body["prompt"])
            self.assertFalse(body["think"])
