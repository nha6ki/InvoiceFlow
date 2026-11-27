from contextlib import closing as _resource_closing
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import review_sheets_ui as app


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
        with _resource_closing(sqlite3.connect(self.db)) as c, c:
            c.executescript('''CREATE TABLE reviews(id INTEGER, status TEXT);
            CREATE TABLE ledger(id INTEGER, review_id INTEGER, supplier TEXT, invoice_number TEXT, invoice TEXT);
            CREATE TABLE events(id INTEGER, review_id INTEGER, action TEXT, actor TEXT, created TEXT, payload TEXT);''')
            c.execute("INSERT INTO reviews VALUES(7,'registered')")
            c.execute('INSERT INTO ledger VALUES(1,7,?,?,?)', ('LE VENDEUR','F202500003',json.dumps(invoice)))
            c.execute("INSERT INTO events VALUES(1,7,'approve',?,?,?)", ('haruki','2026-11-26T21:51:28+00:00',json.dumps({'after':invoice})))
        app.initialize(self.db)
        self.webhook = ThreadingHTTPServer(('127.0.0.1',0), Webhook)
        self.webhook.payloads = []
        self.webhook.confirm = True
        self.wthread = threading.Thread(target=self.webhook.serve_forever)
        self.wthread.start()
        self.srv = app.server(self.db,0, f'http://127.0.0.1:{self.webhook.server_port}/webhook',2)
        self.thread = threading.Thread(target=self.srv.serve_forever)
        self.thread.start()

    def tearDown(self):
        for srv, thread in [(self.srv,self.thread),(self.webhook,self.wthread)]:
            srv.shutdown();srv.server_close();thread.join()
        self.temp.cleanup()

    def post(self, token=True, body=None):
        request = Request(f'http://127.0.0.1:{self.srv.server_port}/api/sheets/send',
                          data=json.dumps(body or {'id':7}).encode(),
                          headers={'Content-Type':'application/json', 'X-Review-Token':self.srv.token if token else ''})
        with urlopen(request,timeout=5) as response:
            return json.load(response)

    def test_http_success_and_retry_use_identical_approved_payload(self):
        self.assertEqual(self.post(body={'id':7, 'invoice':{'gross_total':'999'}})['status'],'confirmed')
        self.assertEqual(self.post()['status'],'confirmed')
        self.assertEqual(self.webhook.payloads[0],self.webhook.payloads[1])
        self.assertEqual(self.webhook.payloads[0]['gross_total'],'12000.00')
        self.assertEqual(self.webhook.payloads[0]['approved_by'],'haruki')
        self.assertEqual(len(app.history(self.db,7)),2)

    def test_generic_ack_is_unknown_and_retry_can_confirm(self):
        self.webhook.confirm=False
        self.assertEqual(self.post()['status'],'unknown')
        self.webhook.confirm=True
        self.assertEqual(self.post()['status'],'confirmed')
        self.assertEqual([x['status'] for x in app.history(self.db,7)],['confirmed','unknown'])

    def test_missing_token_blocks_delivery(self):
        with self.assertRaises(HTTPError) as ctx:self.post(False)
        self.addCleanup(ctx.exception.close)
        self.assertEqual(ctx.exception.code,403)
        self.assertEqual(self.webhook.payloads,[])

    def test_unapproved_blocks_delivery(self):
        with _resource_closing(sqlite3.connect(self.db)) as c, c:c.execute("UPDATE reviews SET status='needs_review'")
        with self.assertRaises(HTTPError) as _caught_http_error:self.post()
        self.addCleanup(_caught_http_error.exception.close)
        self.assertEqual(self.webhook.payloads,[])

    def test_parallel_send_is_blocked(self):
        self.srv.delivery_lock.acquire()
        try:
            with self.assertRaises(ValueError):app.deliver(self.srv,7)
            self.assertEqual(self.webhook.payloads,[])
        finally:self.srv.delivery_lock.release()

    def test_timeout_and_restart_remain_unknown(self):
        with patch.object(app.sender,'send',side_effect=TimeoutError('timed out')):
            self.assertEqual(app.deliver(self.srv,7)['status'],'unknown')
        with _resource_closing(sqlite3.connect(self.db)) as c, c:c.execute("UPDATE sheets_deliveries SET status='sending'")
        app.initialize(self.db)
        self.assertEqual(app.history(self.db,7)[0]['status'],'unknown')

    def test_page_and_missing_db(self):
        with urlopen(f'http://127.0.0.1:{self.srv.server_port}/') as r:html=r.read().decode()
        self.assertIn('Google Sheetsへ送信',html)
        self.assertNotIn('__TOKEN__',html)
        absent=self.db.parent/'absent.sqlite'
        with self.assertRaises(sqlite3.OperationalError):app.initialize(absent)
        self.assertFalse(absent.exists())


if __name__=='__main__':unittest.main()
