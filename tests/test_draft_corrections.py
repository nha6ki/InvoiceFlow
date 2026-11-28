from contextlib import closing
import copy
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest

from invoiceflow import review_flow as flow
from invoiceflow import review_ui as ui
from invoiceflow import workflow
class DraftCorrectionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = Path(self.temp.name) / 'review.sqlite'
        source = workflow.reference_invoice(workflow.DATA / 'UC12_F202600025_SOUS-LIGNE_EXTENDED_FX.pdf', include_structure=True)
        source['lines'][3]['unit_price'] = '0.00'
        answer = Path(self.temp.name) / 'invoice.json'
        answer.write_text(json.dumps(source))
        with closing(flow.connect(self.db)) as conn:
            self.ident = flow.ingest(conn, answer, {'matching': 'review_only', 'lines': []}, False)['id']
            self.before = ui.detail(conn, self.ident)['current']
        self.corrected = copy.deepcopy(self.before)
        self.corrected['lines'][3]['unit_price'] = None

    def test_persisted_audit_and_blocked_approval(self):
        with closing(flow.connect(self.db)) as conn:
            result = flow.save_draft(conn, self.ident, 'Reviewer', 'Original price cell is blank', self.corrected, self.before)
            self.assertEqual(result['status'], 'needs_review')
        with closing(flow.connect(self.db)) as conn:
            detail = ui.detail(conn, self.ident)
            self.assertIsNone(detail['current']['lines'][3]['unit_price'])
            self.assertEqual(detail['raw']['lines'][3]['unit_price'], '0.00')
            event = detail['events'][-1]
            self.assertEqual(event['action'], 'save_draft')
            self.assertEqual(event['actor'], 'Reviewer')
            self.assertEqual(event['note'], 'Original price cell is blank')
            self.assertTrue(event['created'])
            self.assertEqual(event['payload']['before'], self.before)
            self.assertEqual(event['payload']['after'], self.corrected)
            result = flow.approve(conn, self.ident, 'Reviewer', 'Check')
            self.assertEqual(result['status'], 'needs_review')
            self.assertIn('unsupported_line_structure', [i['reason'] for i in result['issues']])
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM ledger').fetchone()[0], 0)

    def test_stale_missing_actor_and_registered_rejected(self):
        with closing(flow.connect(self.db)) as conn:
            with self.assertRaises(ValueError):
                flow.save_draft(conn, self.ident, '', 'Reason', self.corrected, self.before)
            flow.save_draft(conn, self.ident, 'R', 'Reason', self.corrected, self.before)
            with self.assertRaises(ValueError):
                flow.save_draft(conn, self.ident, 'R', 'Stale', self.before, self.before)
            unchanged = flow.save_draft(conn, self.ident, 'R', 'No change', self.corrected, self.corrected)
            self.assertTrue(unchanged['unchanged'])
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM events WHERE action='save_draft'").fetchone()[0], 1)
            with conn:
                conn.execute("UPDATE reviews SET status='registered' WHERE id=?", (self.ident,))
            with self.assertRaises(ValueError):
                flow.save_draft(conn, self.ident, 'R', 'Reason', self.before, self.corrected)

    @unittest.skipUnless(os.environ.get('RUN_BROWSER_TEST') == '1', 'Browser test disabled')
    def test_browser_null_save_reload_and_approval_hold(self):
        from playwright.sync_api import sync_playwright, expect
        server = ui.server(self.db, 0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(executable_path=os.environ.get('INVOICE_REVIEW_CHROMIUM'))
                page = browser.new_page()
                page.goto(f'http://127.0.0.1:{server.server_port}')
                page.get_by_role('button', name='開く', exact=True).click()
                page.locator('#lines tr:nth-child(4) input[data-key="unit_price"]').fill('')
                page.locator('#actor').fill('Reviewer')
                page.locator('#note').fill('Original price cell blank')
                page.locator('#source-checked').check()
                page.locator('#exceptions-checked').check()
                with page.expect_download():
                    page.locator('#confirm-transcription').click()
                expect(page.locator('#history')).to_contain_text('save_draft')
                page.reload()
                page.get_by_role('button', name='開く', exact=True).click()
                expect(page.locator('#lines tr:nth-child(4) input[data-key="unit_price"]')).to_have_value('')
                self.assertEqual(page.locator('#approve, #save-draft').count(), 0)
                with closing(flow.connect(self.db)) as conn:
                    detail = ui.detail(conn, self.ident)
                    self.assertEqual(detail['transcription']['status'], 'confirmed')
                    self.assertIsNone(detail['current']['lines'][3]['unit_price'])
                    self.assertEqual(detail['raw']['lines'][3]['unit_price'], '0.00')
                    held = flow.approve(conn, self.ident, 'Reviewer', 'Still unsupported')
                    self.assertEqual(held['status'], 'needs_review')
                    self.assertEqual(conn.execute('SELECT COUNT(*) FROM ledger').fetchone()[0], 0)
                browser.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join()
