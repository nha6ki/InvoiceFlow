"""Local review UI with explicit, auditable Google Sheets delivery."""
from .paths import PROJECT_ROOT, WEB_ROOT
import argparse
from contextlib import closing
import fcntl
import json
import math
from pathlib import Path
import secrets
import sqlite3
import threading
from http.server import ThreadingHTTPServer
from urllib.parse import urlsplit
from . import review_ui as ui
from . import send_to_sheets as sender
ROOT = PROJECT_ROOT


def initialize(db):
    # A misspelled path must never create an empty review database.
    with closing(sqlite3.connect(Path(db).resolve().as_uri() + '?mode=rw', uri=True)) as conn:
        conn.execute('SELECT id FROM reviews LIMIT 1')
        sender.delivery_table(conn)
        conn.execute('''CREATE TABLE IF NOT EXISTS sheets_deliveries (
          id INTEGER PRIMARY KEY, review_id INTEGER NOT NULL,
          ledger_id INTEGER NOT NULL, record_key TEXT NOT NULL,
          started TEXT NOT NULL, finished TEXT, status TEXT NOT NULL,
          message TEXT NOT NULL)''')
        conn.execute("UPDATE sheets_deliveries SET status='unknown', message=? WHERE status='sending'",
                     ('前回の送信中に画面サーバーが終了しました。n8nの実行履歴とシートを確認してください。',))
        conn.commit()


def history(db, review_id):
    with closing(sqlite3.connect(db)) as conn:
        conn.row_factory = sqlite3.Row
        return [dict(r) for r in conn.execute(
            """SELECT id,review_id,record_key,started,finished,status,message FROM transcription_deliveries
               WHERE review_id=? UNION ALL
               SELECT id,review_id,record_key,started,finished,status,'旧方式：' || message FROM sheets_deliveries
               WHERE review_id=? ORDER BY started DESC LIMIT 20""", (review_id,review_id))]



def deliver(server, review_id):
    if not server.delivery_lock.acquire(blocking=False):
        raise ValueError('別の送信が進行中です。完了後に再試行してください。')
    try:
        result = sender.deliver_confirmed(server.db, review_id, server.webhook_url, server.delivery_timeout)
        return {**result, 'history': history(server.db, review_id)}
    finally:
        server.delivery_lock.release()


class Handler(ui.Handler):
    def do_GET(self):
        path = urlsplit(self.path).path
        if path == '/':
            html = ui.render_html()
            extra = (WEB_ROOT / 'sheets_panel.html').read_text()
            html = html.replace('</html>', extra + '</html>').replace('__TOKEN__', self.server.token)
            return self.reply(html.encode(), kind='text/html; charset=utf-8')
        if path.startswith('/api/sheets/history/'):
            try:
                review_id = int(path.rsplit('/', 1)[-1])
                return self.reply(history(self.server.db, review_id))
            except (ValueError, sqlite3.Error) as exc:
                return self.reply({'error': str(exc)}, 400)
        return super().do_GET()

    def do_POST(self):
        if urlsplit(self.path).path != '/api/sheets/send':
            return super().do_POST()
        if self.headers.get('X-Review-Token') != self.server.token:
            return self.reply({'error': '画面を再読み込みしてください。'}, 403)
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size < 4096:
                raise ValueError('Invalid request size')
            body = json.loads(self.rfile.read(size))
            if not isinstance(body, dict) or type(body.get('id')) is not int or body['id'] <= 0:
                raise ValueError('Invalid review ID')
            # The browser supplies only a review ID. Confirmed values come from the DB.
            result = deliver(self.server, body['id'])
        except (ValueError, TypeError, KeyError, OSError, sqlite3.Error) as exc:
            return self.reply({'error': str(exc)}, 400)
        return self.reply(result)


def server(db, port=8765, url=sender.DEFAULT_URL, timeout=60):
    parsed = urlsplit(url)
    if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError('Invalid webhook URL')
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError('Timeout must be positive and finite')
    srv = ThreadingHTTPServer(('127.0.0.1', port), Handler)
    srv.db = Path(db).resolve()
    srv.token = secrets.token_urlsafe(32)
    srv.webhook_url = url
    srv.delivery_timeout = timeout
    srv.delivery_lock = threading.Lock()
    return srv


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', type=Path, default=ROOT / 'review.sqlite')
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--url', default=sender.DEFAULT_URL)
    parser.add_argument('--timeout', type=float, default=60)
    args = parser.parse_args()
    # Prevent two UI processes from sending concurrently for the same DB (WSL/Linux).
    with open(str(args.db.resolve()) + '.sheets.lock', 'a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.exit(1, '送信画面はすでに起動しています。既存の画面を使用してください。\n')
        srv = server(args.db, args.port, args.url, args.timeout)
        try:
            initialize(args.db)
            print(f'Open http://localhost:{srv.server_port} (Ctrl+C to stop)', flush=True)
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            # Wait for active delivery before releasing the process lock.
            srv.server_close()


if __name__ == '__main__':
    main()
