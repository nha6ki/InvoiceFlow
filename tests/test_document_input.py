"""Real image/PDF preparation and review transport with a stubbed model response."""
from contextlib import closing
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import urlopen

from PIL import Image
from pypdf import PdfWriter

from invoiceflow import document_input
from invoiceflow import extract_invoice
from invoiceflow import review_flow
from invoiceflow import review_ui
class DocumentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / 'photo.jpg'
        exif = Image.Exif()
        exif[274] = 6
        Image.new('RGB', (80, 40), 'white').save(self.source, exif=exif)
        self.po = json.loads((review_ui.ROOT / 'fixtures/po-uc1.json').read_text())
        self.invoice = dict(invoice_number='IMAGE-001', issue_date='2025-07-01',
                            supplier=self.po['supplier'], currency='EUR',
                            po_number=self.po['po_number'], gross_total='12000',
                            lines=[dict(line, line_id=str(i)) for i, line in enumerate(self.po['lines'], 1)])

    def extract(self, **kwargs):
        body = {'done': True, 'done_reason': 'stop', 'response': json.dumps(self.invoice)}
        with patch('invoiceflow.extract_invoice.urlopen', return_value=io.BytesIO(b'{"capabilities":["vision"]}')), \
             patch('invoiceflow.vision_backend.urlopen', return_value=io.BytesIO(json.dumps(body).encode())) as model:
            folder = extract_invoice.extract(self.source, self.root / 'vision-results-test', **kwargs)
        payload = json.loads(model.call_args.args[0].data)
        self.assertEqual(len(payload['images']), 1)
        self.assertNotIn(self.invoice['invoice_number'], payload['prompt'])
        return folder

    def test_exif_orientation_and_transparency(self):
        pages = document_input.prepare_pages(self.source, self.root, max_edge=60)
        with Image.open(io.BytesIO(pages[0])) as image:
            self.assertEqual(image.size, (30, 60))
        png = self.root / 'transparent.png'
        Image.new('RGBA', (10, 10), (0, 0, 0, 0)).save(png)
        with Image.open(io.BytesIO(document_input.prepare_pages(png, self.root)[0])) as image:
            self.assertEqual(image.getpixel((0, 0)), (255, 255, 255))

    def test_multipage_pdf_order_and_limit(self):
        pdf = self.root / 'two-pages.pdf'
        writer = PdfWriter()
        writer.add_blank_page(width=72, height=144)
        writer.add_blank_page(width=144, height=72)
        writer.write(pdf)
        pages = document_input.prepare_pages(pdf, self.root, max_edge=300)
        sizes = [Image.open(io.BytesIO(page)).size for page in pages]
        self.assertEqual(sizes, [(150, 300), (300, 150)])
        with patch('invoiceflow.document_input.run') as render:
            with self.assertRaisesRegex(ValueError, '2 pages'):
                document_input.prepare_pages(pdf, self.root, max_pages=1)
            render.assert_not_called()

    def test_corrupt_and_mislabeled_images_rejected(self):
        bad = self.root / 'bad.png'
        bad.write_bytes(b'broken')
        with self.assertRaises(OSError):
            document_input.prepare_pages(bad, self.root)
        bad.write_bytes(self.source.read_bytes())
        with self.assertRaisesRegex(ValueError, 'extension'):
            document_input.prepare_pages(bad, self.root)

    def test_source_link_and_independent_reference(self):
        reference = self.root / 'truth.json'
        reference.write_text(json.dumps(self.invoice))
        folder = self.extract(reference=reference)
        self.assertEqual(json.loads((folder / 'report.json').read_text())['status'], 'pass')
        with patch.object(review_ui, 'ROOT', self.root):
            source, media = review_ui.source_document(folder / 'invoice.stream.jsonl')
            self.assertEqual(media, 'image/jpeg')
            self.assertEqual(source.read_bytes(), self.source.read_bytes())
            source.write_bytes(b'changed')
            self.assertIsNone(review_ui.source_document(folder / 'invoice.json'))
        self.assertNotEqual(folder, self.extract())

    def test_path_escape_rejected(self):
        folder = self.extract()
        metadata = folder / 'invoice.source.json'
        obj = json.loads(metadata.read_text())
        obj['file'] = '../../photo.jpg'
        metadata.write_text(json.dumps(obj))
        with patch.object(review_ui, 'ROOT', self.root):
            self.assertIsNone(review_ui.source_document(folder / 'invoice.stream.jsonl'))

    def test_truncation_saved_as_error_without_success_metadata(self):
        response = {'done': True, 'done_reason': 'length', 'response': '{}'}
        with patch('invoiceflow.extract_invoice.urlopen', return_value=io.BytesIO(b'{"capabilities":["vision"]}')), \
             patch('invoiceflow.vision_backend.urlopen', return_value=io.BytesIO(json.dumps(response).encode())):
            with self.assertRaisesRegex(ValueError, 'truncated'):
                extract_invoice.extract(self.source, self.root / 'vision-results-fail')
        folder = next((self.root / 'vision-results-fail').iterdir())
        self.assertEqual(json.loads((folder / 'report.json').read_text())['status'], 'error')
        self.assertFalse((folder / 'invoice.source.json').exists())

    def test_review_source_http_and_browser(self):
        folder = self.extract()
        db = self.root / 'review.sqlite'
        with closing(review_flow.connect(db)) as conn, conn:
            review_flow.ingest(conn, folder / 'invoice.stream.jsonl', self.po, False)
        with patch.object(review_ui, 'ROOT', self.root):
            # Package assets are independent of the temporary runtime-data root.
            server = review_ui.server(db, 0)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            url = f'http://127.0.0.1:{server.server_port}'
            try:
                with urlopen(url + '/api/review/1') as response:
                    detail = json.load(response)
                self.assertTrue(detail['document_available'])
                self.assertFalse(detail['pdf_available'])
                with urlopen(url + '/source/1') as response:
                    self.assertEqual(response.headers['Content-Type'], 'image/jpeg')
                    self.assertEqual(response.read(), self.source.read_bytes())
                if os.environ.get('RUN_BROWSER_TEST') == '1':
                    from playwright.sync_api import sync_playwright, expect
                    with sync_playwright() as playwright:
                        browser = playwright.chromium.launch(executable_path=os.environ.get('INVOICE_REVIEW_CHROMIUM'))
                        page = browser.new_page()
                        page.goto(url)
                        page.get_by_role('button', name='開く', exact=True).click()
                        expect(page.locator('#source-image')).to_be_visible()
                        page.wait_for_function('document.getElementById("source-image").naturalWidth > 0')
                        expect(page.locator('#pdf')).to_be_hidden()
                        page.locator('#actor').fill('Image test')
                        page.locator('#note').fill('Checked source image')
                        page.locator('#source-checked').check()
                        if page.locator('#exceptions-checked').is_visible():
                            page.locator('#exceptions-checked').check()
                        with page.expect_download():
                            page.locator('#confirm-transcription').click()
                        with closing(review_flow.connect(db)) as conn:
                            self.assertEqual(review_ui.detail(conn, 1)['transcription']['status'], 'confirmed')
                            self.assertEqual(conn.execute('SELECT COUNT(*) FROM ledger').fetchone()[0], 0)
                        browser.close()
                (folder / 'original.jpg').write_bytes(b'changed')
                with self.assertRaises(HTTPError) as error:
                    urlopen(url + '/source/1')
                error.exception.close()
                self.assertEqual(error.exception.code, 404)
            finally:
                server.shutdown()
                server.server_close()
                thread.join()
