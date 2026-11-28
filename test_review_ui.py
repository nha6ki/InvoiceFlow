from contextlib import closing as _resource_closing
import copy,json,tempfile,threading,unittest,os
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.error import HTTPError
import review_ui as ui
import review_flow as flow

class UITests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name)
        self.db=self.root/"review.sqlite"
        po=json.loads((ui.ROOT/"fixtures/po-uc1.json").read_text())
        self.obj={"invoice_number":"TEST-001","issue_date":"2025-07-01","supplier":"LE VENDEUR",
          "currency":"EUR","po_number":po["po_number"],"gross_total":"12000",
          "lines":[dict(l,line_id=str(i)) for i,l in enumerate(po["lines"],1)]}
        answer=self.root/"answer.json";answer.write_text(json.dumps(self.obj))
        with _resource_closing(flow.connect(self.db)) as conn, conn:flow.ingest(conn,answer,po,False)
        self.srv=ui.server(self.db,0);self.thread=threading.Thread(target=self.srv.serve_forever,daemon=True);self.thread.start()
        self.url=f"http://127.0.0.1:{self.srv.server_port}"
    def tearDown(self):
        self.srv.shutdown();self.srv.server_close();self.thread.join();self.tmp.cleanup()
    def post(self,path,body,token=True):
        headers={"Content-Type":"application/json"}
        if token:headers["X-Review-Token"]=self.srv.token
        with urlopen(Request(self.url+path,data=json.dumps(body).encode(),headers=headers)) as r:return json.load(r)
    def test_token_and_approval_history(self):
        with self.assertRaises(HTTPError) as ctx:self.post("/api/approve",{},False)
        self.addCleanup(ctx.exception.close)
        self.assertEqual(ctx.exception.code,403)
        bad=copy.deepcopy(self.obj);bad["lines"][0]["unit_price"]="4"
        r=self.post("/api/approve",{"id":1,"invoice":bad,"actor":"tester","note":"Wrong"})
        self.assertEqual(r["status"],"needs_review")
        for _ in range(2):
            r=self.post("/api/approve",{"id":1,"invoice":self.obj,"actor":"tester","note":"Original inspected"})
            self.assertEqual(r["status"],"registered")
        with _resource_closing(flow.connect(self.db)) as conn, conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM ledger").fetchone()[0],1)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM events WHERE action='approve'").fetchone()[0],1)
    def test_transcription_http_token_export_and_invalidation(self):
        with self.assertRaises(HTTPError) as ctx:
            self.post('/api/confirm-transcription', {}, False)
        self.addCleanup(ctx.exception.close)
        self.assertEqual(ctx.exception.code, 403)
        with urlopen(self.url+'/api/review/1') as response:
            detail=json.load(response)
        body=dict(id=1, invoice=detail['current'], revision=detail['transcription']['revision'],
                  actor='Tester', note='Source reviewed', source_checked=True, exceptions_checked=True)
        result=self.post('/api/confirm-transcription', body)
        self.assertEqual(result['status'],'confirmed')
        exported=self.post('/api/export-transcription',dict(id=1,revision=result['revision']))
        self.assertIn('not_approved',exported['csv'])
        changed=copy.deepcopy(detail['current']);changed['gross_total']='12001'
        self.post('/api/save-draft',dict(id=1,invoice=changed,expected_current=detail['current'],actor='Tester',note='Changed'))
        with self.assertRaises(HTTPError) as ctx:
            self.post('/api/export-transcription',dict(id=1,revision=result['revision']))
        self.addCleanup(ctx.exception.close)
        self.assertEqual(ctx.exception.code,400)

    @unittest.skipUnless(os.environ.get("RUN_BROWSER_TEST")=="1", "Set RUN_BROWSER_TEST=1 with installed Playwright Chromium")
    def test_browser_review(self):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser=p.chromium.launch(headless=True)
            page=browser.new_page(viewport={"width":1440,"height":1050})
            page.goto(self.url);page.get_by_role("button",name="開く",exact=True).click()
            page.locator("#detail").wait_for(state="visible")
            unit=page.locator('#lines tr:first-child input[data-key="unit_price"]')
            unit.fill("4")
            page.locator("#actor").fill("tester")
            page.locator("#note").fill("Browser test correction")
            page.locator("#save-draft").click()
            page.wait_for_function("document.getElementById('history').textContent.includes('save_draft')")
            unit.fill("40")
            page.locator("#save-draft").click()
            page.wait_for_function("!document.getElementById('confirm-transcription').disabled")
            page.locator("#source-checked").check()
            if page.locator("#exceptions-checked").is_visible():
                page.locator("#exceptions-checked").check()
            with page.expect_download():
                page.locator("#confirm-transcription").click()
            self.assertEqual(page.locator("#approve, #validate, #ledger").count(),0)
            with _resource_closing(flow.connect(self.db)) as conn, conn:
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM ledger").fetchone()[0],0)
            page.screenshot(path="/tmp/invoice-review-ui.png",full_page=True)
            browser.close()

    def test_page_detail_ledger_and_pdf_missing(self):
        with urlopen(self.url) as r:
            html=r.read().decode()
            self.assertIn("Invoice Review",html)
            self.assertNotIn("__TOKEN__",html)
            self.assertIn(self.srv.token,html)
        with urlopen(self.url+"/api/review/1") as r:
            obj=json.load(r)
            self.assertEqual(obj["current"]["invoice_number"],"TEST-001")
            self.assertFalse(obj["pdf_available"])
        with self.assertRaises(HTTPError) as ctx:
            urlopen(self.url+"/pdf/1")
        self.addCleanup(ctx.exception.close)
        self.assertEqual(ctx.exception.code,404)
        with urlopen(self.url+"/api/ledger") as r:
            self.assertEqual(json.load(r),[])
