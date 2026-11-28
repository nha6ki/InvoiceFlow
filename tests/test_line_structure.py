from contextlib import closing
import copy
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from invoiceflow import extract_invoice
from invoiceflow import review_flow as flow
from invoiceflow import review_ui as ui
from invoiceflow.vision_backend import ollama_extract, evaluate
from invoiceflow import workflow
PDF = workflow.DATA / 'UC12_F202600025_SOUS-LIGNE_EXTENDED_FX.pdf'


class LineStructureTests(unittest.TestCase):
    def setUp(self):
        self.reference = workflow.reference_invoice(PDF, include_structure=True)

    def test_xml_structure_and_missing_price(self):
        lines = self.reference['lines']
        self.assertEqual([line['line_type'] for line in lines], ['GROUP', 'DETAIL', 'DETAIL', 'INFORMATION'])
        self.assertEqual([line['parent_line_id'] for line in lines], [None, '1', '1', None])
        self.assertEqual(lines[0]['description'], 'MA PETITE HISTOIRE ET DOUDOU')
        self.assertIsNone(lines[3]['unit_price'])
        plain = workflow.reference_invoice(PDF)
        self.assertNotIn('line_type', plain['lines'][0])

    def test_structure_prompt_and_field_validation(self):
        def response(obj):
            return io.BytesIO(json.dumps({'done': True, 'response': json.dumps(obj)}).encode())
        with patch('invoiceflow.vision_backend.urlopen', return_value=response(self.reference)) as generate:
            output = ollama_extract('DO_NOT_SEND', 'mock', 'http://local', images=['image'], line_structure=True)
        prompt = json.loads(generate.call_args.args[0].data)['prompt']
        self.assertIn('parent_line_id', prompt)
        self.assertIn('blank unit price must be null', prompt)
        self.assertNotIn('DO_NOT_SEND', prompt)
        self.assertIsNone(output['lines'][3]['unit_price'])
        invalid = copy.deepcopy(self.reference)
        del invalid['lines'][0]['parent_line_id']
        with patch('invoiceflow.vision_backend.urlopen', return_value=response(invalid)):
            with self.assertRaises(ValueError):
                ollama_extract('', 'mock', 'http://local', images=['image'], line_structure=True)

    def test_evaluation_includes_parent_and_null_zero_difference(self):
        predicted = copy.deepcopy(self.reference)
        predicted['lines'][1]['parent_line_id'] = '9'
        predicted['lines'][3]['unit_price'] = '0.00'
        self.assertEqual(evaluate(self.reference, predicted, include_structure=True),
                         ['line[2].parent_line_id', 'line[4].unit_price'])
        normalized, _ = flow.normalize(predicted, comma=True)
        self.assertEqual(normalized['lines'][1]['parent_line_id'], '9')

    def test_old_annotated_ids_are_also_held(self):
        for annotation in ('1 GROUP', '2 DETAIL #Parent: 1', '4 INFORMATION'):
            with self.subTest(annotation=annotation):
                self.assertTrue(flow.structure_issues({'lines': [{'line_id': annotation}]}))
        self.assertFalse(flow.structure_issues({'lines': [{'line_id': '1', 'description': 'Notes'}]}))

    def test_correction_cannot_remove_structure_to_approve(self):
        po = json.loads((workflow.ROOT / 'fixtures/po-uc1.json').read_text())
        normal = dict(invoice_number='STRUCT-001', issue_date='2025-07-01',
                      supplier=po['supplier'], currency=po['currency'], po_number=po['po_number'],
                      gross_total='12000', lines=[dict(line, line_id=str(i)) for i,line in enumerate(po['lines'],1)])
        typed = copy.deepcopy(normal)
        typed['lines'][0]['line_type'] = 'GROUP'
        with tempfile.TemporaryDirectory() as folder, closing(flow.connect(':memory:')) as conn:
            answer = Path(folder) / 'answer.json'
            answer.write_text(json.dumps(typed))
            ident = flow.ingest(conn, answer, po, False)['id']
            result = flow.approve(conn, ident, 'Test', 'Removed fields', corrected=normal)
            self.assertEqual(result['status'], 'needs_review')
            self.assertIn('unsupported_line_structure', [i['reason'] for i in result['issues']])
            self.assertIn('unsupported_line_structure', [i['reason'] for i in ui.validate_draft(conn, ident, normal)['issues']])
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM ledger').fetchone()[0], 0)

    def test_review_without_po_and_later_po_binding(self):
        with tempfile.TemporaryDirectory() as folder, closing(flow.connect(':memory:')) as conn:
            answer = Path(folder) / 'answer.json'
            answer.write_text(json.dumps(self.reference))
            ident = flow.ingest(conn, answer, {'matching': 'review_only', 'lines': []}, False)['id']
            result = flow.approve(conn, ident, 'Test', 'Viewed source')
            self.assertEqual(result['status'], 'needs_review')
            self.assertIn('purchase_order_unavailable', [i['reason'] for i in result['issues']])
            self.assertEqual(ui.list_reviews(conn)[0]['status'], 'needs_review')
            self.assertEqual(ui.detail(conn, ident)['current']['lines'][1]['parent_line_id'], '1')
            po = json.loads((workflow.ROOT / 'fixtures/po-uc1.json').read_text())
            updated = flow.ingest(conn, answer, po, False, replace_draft_context=True)
            self.assertEqual(updated['id'], ident)
            self.assertEqual(updated['status'], 'needs_review')

    def test_end_to_end_evaluation_after_inference(self):
        stream = json.dumps({'done': True, 'response': json.dumps(self.reference)}).encode()
        with tempfile.TemporaryDirectory() as folder, \
             patch('invoiceflow.extract_invoice.urlopen', return_value=io.BytesIO(b'{"capabilities":["vision"]}')), \
             patch('invoiceflow.vision_backend.urlopen', return_value=io.BytesIO(stream)) as generate:
            output = extract_invoice.extract(PDF, folder, line_structure=True, reference_pdf=PDF)
            report = json.loads((output/'report.json').read_text())
            self.assertEqual(report['differences'], [])
            self.assertEqual(report['decimal_normalized_differences'], [])
            self.assertNotIn('LIVRE-JOUET', json.loads(generate.call_args.args[0].data)['prompt'])

    @unittest.skipUnless(os.environ.get('RUN_BROWSER_TEST') == '1', 'Browser test disabled')
    def test_browser_shows_structure_and_blocks_approval(self):
        from playwright.sync_api import sync_playwright, expect
        with tempfile.TemporaryDirectory() as folder:
            answer = Path(folder) / 'answer.json'
            answer.write_text(json.dumps(self.reference))
            database = Path(folder) / 'review.sqlite'
            with closing(flow.connect(database)) as conn:
                flow.ingest(conn, answer, {'matching': 'review_only', 'lines': []}, False)
            server = ui.server(database, 0)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as playwright:
                    browser = playwright.chromium.launch(executable_path=os.environ.get('INVOICE_REVIEW_CHROMIUM'))
                    page = browser.new_page()
                    page.goto(f'http://127.0.0.1:{server.server_port}')
                    page.get_by_role('button', name='開く', exact=True).click()
                    expect(page.locator('#structure')).to_be_visible()
                    expect(page.locator('#structure-table')).to_contain_text('GROUP')
                    expect(page.locator('#structure-table')).to_contain_text('MA PETITE HISTOIRE ET DOUDOU')
                    expect(page.locator('#structure-table tr').last).to_contain_text('—')
                    page.locator('#actor').fill('Test')
                    page.locator('#note').fill('Source inspected')
                    page.locator('#source-checked').check()
                    page.locator('#exceptions-checked').check()
                    with page.expect_download():
                        page.locator('#confirm-transcription').click()
                    self.assertEqual(page.locator('#approve').count(), 0)
                    with closing(flow.connect(database)) as conn:
                        self.assertEqual(ui.detail(conn, 1)['transcription']['status'], 'confirmed')
                        held = flow.approve(conn, 1, 'Test', 'Matching still unsupported')
                        self.assertEqual(held['status'], 'needs_review')
                        self.assertIn('unsupported_line_structure', [issue['reason'] for issue in held['issues']])
                        self.assertEqual(conn.execute('SELECT COUNT(*) FROM ledger').fetchone()[0], 0)
                    browser.close()
            finally:
                server.shutdown()
                server.server_close()
                thread.join()
