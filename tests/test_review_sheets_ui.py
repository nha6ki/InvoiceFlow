from contextlib import closing as _resource_closing
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import patch, MagicMock
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from invoiceflow import review_sheets_ui as app
from invoiceflow import review_flow as flow
from invoiceflow import transcription as t
class Webhook(BaseHTTPRequestHandler):
    def do_POST(self):
        obj = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        self.server.payloads.append(obj)
        result = obj if self.server.confirm else {'message': 'Workflow was started'}
        data = json.dumps(result).encode()
        self.send_response(200)
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)
    def log_message(self, *args):
        pass


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / 'review.sqlite'
        invoice = dict(invoice_number='F202500003', issue_date='2025-07-01', supplier='LE VENDEUR',
                       currency='EUR', gross_total='12000.00', po_number='PO202525478', lines=[])
        source = Path(self.temp.name) / 'invoice.json'
        source.write_text(json.dumps(invoice))
        with _resource_closing(flow.connect(self.db)) as c:
            flow.ingest(c, source, {'matching':'review_only','lines':[]}, False)
            self.confirm(c)
        app.initialize(self.db)
        self.webhook = ThreadingHTTPServer(('127.0.0.1',0), Webhook)
        self.webhook.payloads = []
        self.webhook.confirm = True
        self.wthread = threading.Thread(target=self.webhook.serve_forever)
        self.wthread.start()
        self.srv = app.server(self.db,0, f'http://127.0.0.1:{self.webhook.server_port}/webhook',2)
        self.thread = threading.Thread(target=self.srv.serve_forever)
        self.thread.start()

    def confirm(self, conn):
        _, invoice, revision, _ = t.snapshot(conn, 1)
        t.confirm(conn, 1, {'invoice':invoice,'revision':revision,'actor':'haruki',
                         'note':'Checked source','source_checked':True,'exceptions_checked':True})

    def test_edit_blocks_and_reconfirm_preserves_key(self):
        self.post()
        old = self.webhook.payloads[-1]
        with _resource_closing(flow.connect(self.db)) as c:
            _, invoice, _, _ = t.snapshot(c,1)
            edited = {**invoice, 'gross_total':'13000.00'}
            flow.save_draft(c,1,'haruki','Correction',edited,invoice)
        with self.assertRaises(HTTPError) as err:self.post()
        err.exception.close()
        self.assertEqual(len(self.webhook.payloads),1)
        with _resource_closing(flow.connect(self.db)) as c:self.confirm(c)
        self.post()
        new = self.webhook.payloads[-1]
        self.assertEqual(new['record_key'],old['record_key'])
        self.assertNotEqual(new['snapshot_sha256'],old['snapshot_sha256'])
        self.assertEqual(new['payment_status'],'not_approved')
        self.assertEqual(new['approved_by'],'')
        with _resource_closing(flow.connect(self.db)) as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM ledger').fetchone()[0],0)

    def test_response_must_include_confirmation_snapshot(self):
        payload = app.sender.load_confirmed_payload(self.db,1)
        for change in ({'snapshot_sha256':'wrong'}, {'confirmed_by':''}, {'payment_status':'approved'}):
            response = MagicMock(); response.__enter__.return_value=response
            response.status=200; response.read.return_value=json.dumps({**payload,**change}).encode()
            with patch.object(app.sender.urllib.request,'build_opener') as build:
                build.return_value.open.return_value=response
                with self.assertRaises(ValueError):app.sender.send(payload,'http://localhost',1)

    def test_write_lock_blocks_edits_during_delivery(self):
        def send(*args):
            with _resource_closing(sqlite3.connect(self.db,timeout=0)) as c:
                with self.assertRaises(sqlite3.OperationalError):
                    c.execute("UPDATE reviews SET status='changed'")
        with patch.object(app.sender,'send',side_effect=send):
            self.assertEqual(app.deliver(self.srv,1)['status'],'confirmed')

    def tearDown(self):
        for srv, thread in [(self.srv,self.thread),(self.webhook,self.wthread)]:
            srv.shutdown();srv.server_close();thread.join()
        self.temp.cleanup()

    def post(self, token=True, body=None):
        request = Request(f'http://127.0.0.1:{self.srv.server_port}/api/sheets/send',
                          data=json.dumps(body or {'id':1}).encode(),
                          headers={'Content-Type':'application/json', 'X-Review-Token':self.srv.token if token else ''})
        with urlopen(request,timeout=5) as response:
            return json.load(response)

    def test_http_success_and_retry_use_identical_confirmed_payload(self):
        self.assertEqual(self.post(body={'id':1, 'invoice':{'gross_total':'999'}})['status'],'confirmed')
        self.assertEqual(self.post()['status'],'confirmed')
        self.assertEqual(self.webhook.payloads[0],self.webhook.payloads[1])
        self.assertEqual(self.webhook.payloads[0]['gross_total'],'12000.00')
        self.assertEqual(self.webhook.payloads[0]['confirmed_by'],'haruki')
        self.assertEqual(len(app.history(self.db,1)),2)

    def test_generic_ack_is_unknown_and_retry_can_confirm(self):
        self.webhook.confirm=False
        self.assertEqual(self.post()['status'],'unknown')
        self.webhook.confirm=True
        self.assertEqual(self.post()['status'],'confirmed')
        self.assertEqual([x['status'] for x in app.history(self.db,1)],['confirmed','unknown'])

    def test_missing_token_blocks_delivery(self):
        with self.assertRaises(HTTPError) as ctx:self.post(False)
        self.addCleanup(ctx.exception.close)
        self.assertEqual(ctx.exception.code,403)
        self.assertEqual(self.webhook.payloads,[])

    def test_unconfirmed_blocks_delivery(self):
        with _resource_closing(sqlite3.connect(self.db)) as c, c:c.execute("DELETE FROM events WHERE action='confirm_transcription'")
        with self.assertRaises(HTTPError) as _caught_http_error:self.post()
        self.addCleanup(_caught_http_error.exception.close)
        self.assertEqual(self.webhook.payloads,[])

    def test_parallel_send_is_blocked(self):
        self.srv.delivery_lock.acquire()
        try:
            with self.assertRaises(ValueError):app.deliver(self.srv,1)
            self.assertEqual(self.webhook.payloads,[])
        finally:self.srv.delivery_lock.release()

    def test_timeout_and_restart_remain_unknown(self):
        with patch.object(app.sender,'send',side_effect=TimeoutError('timed out')):
            self.assertEqual(app.deliver(self.srv,1)['status'],'unknown')
        with _resource_closing(sqlite3.connect(self.db)) as c, c:c.execute("UPDATE transcription_deliveries SET status='unknown'")
        app.initialize(self.db)
        self.assertEqual(app.history(self.db,1)[0]['status'],'unknown')

    def test_page_and_missing_db(self):
        with urlopen(f'http://127.0.0.1:{self.srv.server_port}/') as r:html=r.read().decode()
        self.assertIn('Google Sheetsへ送信',html)
        self.assertNotIn('__TOKEN__',html)
        absent=self.db.parent/'absent.sqlite'
        with self.assertRaises(sqlite3.OperationalError):app.initialize(absent)
        self.assertFalse(absent.exists())


if __name__=='__main__':unittest.main()
