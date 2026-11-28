"""Host the existing Invoice Review UI with isolated demo data."""

from contextlib import closing, contextmanager
from dataclasses import dataclass
from http.cookies import SimpleCookie, CookieError
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import tempfile
from threading import BoundedSemaphore, Lock
from time import monotonic
from types import SimpleNamespace
from urllib.parse import urlsplit

import review_flow as flow
import review_ui as ui
import three_way

ROOT = Path(__file__).resolve().parent
FIXTURES = ROOT / "fixtures"
COOKIE = "invoiceflow_review"
TTL = 60 * 60
CAPACITY = 64
MAX_BODY = 32768
PARTIAL = FIXTURES / "three-way"
AMOUNT = FIXTURES / "amount-review" / "UC1_F202500003_00-INV_20250701_EN16931_FX.json"
REVIEW_PATH = re.compile(r"/(?:api/review|pdf)/[1-3]")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


PO = read(FIXTURES / "po-three-way.json")
EXTRA = read(PARTIAL / "receipt-2.json")


def seed(path):
    with closing(flow.connect(path)) as conn:
        three_way.add_receipt(conn, PO, read(PARTIAL / "receipt-1.json"), flow.num, flow.now)
        first = flow.ingest(conn, PARTIAL / "invoice-1.json", PO, False)
        result = flow.approve(conn, first["id"], "Demo", "Opening approval", confirmed_gross_total="400.00")
        if result["status"] != "registered":
            raise RuntimeError("Could not seed the prior approval")
        flow.ingest(conn, PARTIAL / "invoice-2.json", PO, False)
        flow.ingest(conn, AMOUNT, read(FIXTURES / "po-uc1.json"), False)


def sample_pdf(invoice):
    """Render the synthetic source values as a small one-page PDF."""
    lines = [
        "SAMPLE INVOICE", "Invoice " + invoice["invoice_number"],
        "Supplier: " + invoice["supplier"], "Order: " + invoice["po_number"],
        "Issued: " + invoice["issue_date"], "Currency: " + invoice["currency"],
        "", "Item | Quantity | Unit price (excl. tax) | Line amount (excl. tax)",
    ]
    for line in invoice["lines"]:
        lines.append(" | ".join(line[key] for key in ("item", "quantity", "unit_price", "line_total")))
    lines += ["", "Invoice total (incl. tax): " + invoice["gross_total"], "", "Synthetic example for Invoice Review."]
    parts = ["BT /F1 12 Tf 50 752 Td 24 TL"]
    for line in lines:
        escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        parts.append(f"({escaped}) Tj T*")
    stream = ("\n".join(parts) + "\nET").encode("ascii")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
    ]
    result = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, content in enumerate(objects, 1):
        offsets.append(len(result))
        result.extend(b"%d 0 obj\n" % number + content + b"\nendobj\n")
    index = len(result)
    result.extend(b"xref\n0 6\n0000000000 65535 f \n")
    for offset in offsets:
        result.extend(b"%010d 00000 n \n" % offset)
    result.extend(b"trailer\n<< /Root 1 0 R /Size 6 >>\nstartxref\n%d\n%%%%EOF\n" % index)
    return bytes(result)


@dataclass
class Session:
    db: Path
    token: str
    touched: float
    users: int = 0


class Sessions:
    def __init__(self, directory):
        self.root = Path(directory)
        self.template = self.root / "seed.sqlite"
        seed(self.template)
        self.items = {}
        self.lock = Lock()

    @contextmanager
    def lease(self, key, create):
        created = False
        with self.lock:
            now = monotonic()
            for expired in [k for k, v in self.items.items() if not v.users and now - v.touched >= TTL]:
                self.items.pop(expired).db.unlink(missing_ok=True)
            value = self.items.get(key)
            if value is None and create and len(self.items) < CAPACITY:
                key = secrets.token_urlsafe(32)
                path = self.root / (key + ".sqlite")
                shutil.copyfile(self.template, path)
                self.items[key] = value = Session(path, secrets.token_urlsafe(32), now)
                created = True
            if value:
                value.touched = now
                value.users += 1
        try:
            yield value, key if created else None
        finally:
            if value:
                with self.lock:
                    value.users -= 1


def public_html(browser=False):
    html = (ROOT / "review_ui.html").read_text(encoding="utf-8")
    intake_start = "<!-- REVIEW_INTAKE_START -->"
    intake_end = "<!-- REVIEW_INTAKE_END -->"
    before, intake = html.split(intake_start)
    _, after = intake.split(intake_end)
    session_help = (
        "処理はブラウザ内で行います。ページを再読み込みすると初期状態に戻ります。"
        if browser else "サンプル以外の個人情報を入力しないでください。セッションは1時間操作がないと終了します。"
    )
    # Keep the IDs used by the original page script, with fixture ingestion disabled.
    html = before + f'''<section><h2>2件の請求書を照合する</h2>
<ol>
<li><strong>明細金額を訂正する · F202500003</strong><br>明細額9,600を原本PDFと照らし合わせ、正しい値に直して「照合し直す」を押します。</li>
<li><strong>分割請求を確認する · DEMO-INV-002</strong><br>受領済み60個のうち40個は請求済みです。今回の30個を承認できない理由を確認し、追加受領を登録します。</li>
</ol>
<p>3件目の DEMO-INV-001 は、上記の40個を登録した請求書です。承認時の記録を参照できます。</p>
<p class="muted">{session_help}</p>
<div hidden><select id="answer"></select><select id="po"></select>
<input id="comma" type="checkbox"><button id="ingest" disabled>取り込む</button></div></section>''' + after
    html = html.replace('<div id="reconciliation" class="scroll" hidden></div>', '<div id="reconciliation" class="scroll" hidden></div><button id="sample-receipt" type="button" hidden>サンプル受領を10個追加</button>')
    script = '''$("sample-receipt").onclick=async()=>{
  try{
    const result=await api("/api/demo/receipt",{});
    if(current){const id=current.id;await load();await openReview(id)}
    message(result.reused?"この受領はすでに登録されています。":"追加受領10個を登録しました。");
  }catch(e){message(e.message)}
};
'''
    if browser:
        html = html.replace("<!-- REVIEW_HEADER_LINK -->",
                            ' · <a style="color:inherit" href="../">プロジェクト紹介</a>')
        html = html.replace("<!-- REVIEW_CLIENT -->", '<script src="./review-client.js?v=review-stages-2"></script>')
        script += '''window.invoiceReviewPDF=id=>"./sample-"+id+".pdf";
message("照合エンジンを読み込んでいます。初回は少し時間がかかります。");'''
    else:
        script += 'window.invoiceReviewPDF=id=>"/pdf/"+id;'
    html = html.replace('reconciliation(current.reconciliation)}', 'reconciliation(current.reconciliation);$("sample-receipt").hidden=current.current.invoice_number!=="DEMO-INV-002" || current.status==="registered"}')
    return html.replace('/* REVIEW_BEFORE_LOAD */', script)


PAGE = public_html()


class PublicHandler(ui.Handler):
    def setup(self):
        self.request.settimeout(8)
        super().setup()

    def end_headers(self):
        self.send_header("X-Frame-Options", "DENY" if urlsplit(self.path).path == "/" else "SAMEORIGIN")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Robots-Tag", "noindex, nofollow")
        if getattr(self, "new_cookie", None):
            secure = "; Secure" if self.secure_cookie else ""
            self.send_header("Set-Cookie", f"{COOKIE}={self.new_cookie}; Path=/; HttpOnly; SameSite=Strict{secure}")
        super().end_headers()

    def do_GET(self):
        self.serve("GET")

    def do_POST(self):
        self.serve("POST")

    def serve(self, method):
        path = urlsplit(self.path).path
        if method == "GET" and path == "/healthz":
            return self.reply({"status": "ok"})
        get_paths = {"/", "/api/reviews", "/api/ledger", "/api/files"}
        post_paths = {"/api/validate", "/api/approve", "/api/save-draft", "/api/confirm-transcription", "/api/export-transcription", "/api/demo/receipt"}
        if ((method == "GET" and path not in get_paths and not REVIEW_PATH.fullmatch(path))
            or (method == "POST" and path not in post_paths)):
            return self.reply({"error": "Not found"}, 404)

        cookies = SimpleCookie()
        try:
            cookies.load(self.headers.get("Cookie", ""))
        except CookieError:
            cookies = SimpleCookie()
        key = cookies[COOKIE].value if COOKIE in cookies else None
        host = self.server
        self.secure_cookie = host.secure_cookie
        with host.sessions.lease(key, create=(path == "/")) as (session, self.new_cookie):
            if not session:
                code = 503 if path == "/" else 403
                return self.reply({"error": "Demo full. Try later." if code == 503 else
                                   "Session expired. Reload the page to start again."}, code)
            self.server = SimpleNamespace(db=session.db, token=session.token)
            try:
                if method == "GET":
                    return self.get_demo(path)
                return self.post_demo(path)
            finally:
                self.server = host

    def get_demo(self, path):
        if path == "/":
            return self.reply(PAGE.replace("__TOKEN__", self.server.token).encode(),
                              kind="text/html; charset=utf-8")
        if path == "/api/files":
            return self.reply({"answers": [], "pos": []})
        if path.startswith("/pdf/"):
            ident = int(path.rsplit("/", 1)[-1])
            source = read({1: PARTIAL / "invoice-1.json", 2: PARTIAL / "invoice-2.json", 3: AMOUNT}[ident])
            if ident == 3:
                source["lines"][0]["line_total"] = "8000.00"
            return self.reply(sample_pdf(source), kind="application/pdf")
        return super().do_GET()

    def post_demo(self, path):
        if not secrets.compare_digest(self.headers.get("X-Review-Token", "").encode(),
                                       self.server.token.encode()):
            return self.reply({"error": "Reload the review page"}, 403)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= MAX_BODY or self.headers.get_content_type() != "application/json":
                raise ValueError("Expected a small JSON request")
            body = json.loads(self.rfile.read(size))
            if path == "/api/demo/receipt":
                with closing(flow.connect(self.server.db)) as conn:
                    result = three_way.add_receipt(conn, PO, EXTRA, flow.num, flow.now)
                return self.reply(result)

            ident = body["id"]
            if type(ident) is not int or ident not in (1, 2, 3):
                raise ValueError("Invalid demo invoice")
            if path == "/api/export-transcription":
                with closing(flow.connect(self.server.db)) as conn:
                    return self.reply(ui.transcription.export_csv(conn, ident, body["revision"]))
            invoice = body["invoice"]
            flow.check_edited_invoice(invoice)
            if type(ident) is not int or ident not in (1, 2, 3) or len(invoice["lines"]) > 12:
                raise ValueError("Invalid demo invoice")
            if any(len(value) > 128 for obj in [invoice, *invoice["lines"]]
                   for key, value in obj.items() if key != "lines" and isinstance(value, str)):
                raise ValueError("Invoice fields are too long")
            if any(isinstance(line.get("lines"), (list, dict)) for line in invoice["lines"]):
                raise ValueError("Invalid invoice line")
            with closing(flow.connect(self.server.db)) as conn:
                if path == "/api/confirm-transcription":
                    return self.reply(ui.transcription.confirm(conn, ident, body))
                if path == "/api/save-draft":
                    return self.reply(flow.save_draft(conn, ident, body["actor"], body["note"], invoice, body["expected_current"]))
                if path == "/api/approve":
                    actor, note = body["actor"], body["note"]
                    if not isinstance(actor, str) or not isinstance(note, str) or len(actor) > 128 or len(note) > 500:
                        raise ValueError("Check the reviewer name and reason")
                    return self.reply(ui.approve_draft(conn, ident, invoice, body))
                with conn:
                    conn.execute("BEGIN")
                    return self.reply(ui.validate_draft(conn, ident, invoice))
        except (ValueError, TypeError, KeyError, ArithmeticError):
            return self.reply({"error": "Check the invoice values and request format"}, 400)


class PublicServer(ThreadingHTTPServer):
    slots = BoundedSemaphore(24)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()


def main():
    with tempfile.TemporaryDirectory(prefix="invoiceflow-public-") as root:
        address = os.environ.get("INVOICEFLOW_BIND", "127.0.0.1")
        with PublicServer((address, int(os.environ.get("PORT", "8768"))), PublicHandler) as server:
            server.sessions = Sessions(root)
            server.secure_cookie = os.environ.get("INVOICEFLOW_SECURE_COOKIE") == "1"
            print(f"Invoice Review listening on {address}:{server.server_port}", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass


if __name__ == "__main__":
    main()
