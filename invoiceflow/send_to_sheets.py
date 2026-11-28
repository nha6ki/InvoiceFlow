"""Send confirmed invoice transcriptions to an n8n Google Sheets upsert workflow."""
import argparse
from contextlib import closing
from . import transcription
from . import review_flow as flow
from decimal import Decimal, InvalidOperation
import re
import hashlib
import math
import json
from pathlib import Path
import sqlite3
import sys
import urllib.error
import urllib.parse
import urllib.request

FIELDS = ('invoice_number', 'issue_date', 'supplier', 'currency', 'gross_total', 'po_number')
DEFAULT_URL = 'http://localhost:5678/webhook/invoiceflow-register'


def load_payloads(db, ledger_id=None):
    # mode=ro prevents silently creating a database for a misspelled path.
    conn = sqlite3.connect(Path(db).resolve().as_uri() + '?mode=ro', uri=True)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute('BEGIN')
        query = '''SELECT l.*, r.status FROM ledger l
                   JOIN reviews r ON r.id=l.review_id'''
        rows = conn.execute(query + (' WHERE l.id=?' if ledger_id is not None else '')
                            + ' ORDER BY l.id', (ledger_id,) if ledger_id is not None else ()).fetchall()
        if ledger_id is not None and not rows:
            raise ValueError(f'Ledger entry {ledger_id} was not found')
        payloads = []
        for row in rows:
            if row['status'] != 'registered':
                raise ValueError(f"Ledger {row['id']} is not registered")
            event = conn.execute('''SELECT actor, created, payload FROM events
                                    WHERE review_id=? AND action='approve'
                                    ORDER BY id DESC LIMIT 1''', (row['review_id'],)).fetchone()
            if event is None or not event['actor'].strip() or not event['created'].strip():
                raise ValueError(f"Ledger {row['id']} has no complete approval event")
            invoice = json.loads(row['invoice'])
            if json.loads(event['payload']).get('after') != invoice:
                raise ValueError(f"Ledger {row['id']} differs from its approval record")
            for key in FIELDS:
                if not isinstance(invoice.get(key), str) or not invoice[key].strip():
                    raise ValueError(f"Ledger {row['id']} has invalid {key}")
            if invoice['supplier'] != row['supplier'] or invoice['invoice_number'] != row['invoice_number']:
                raise ValueError(f"Ledger {row['id']} identity does not match invoice")
            identity = json.dumps([invoice['supplier'], invoice['invoice_number']],
                                  ensure_ascii=False, separators=(',', ':'))
            payloads.append({
                'record_key': hashlib.sha256(identity.encode('utf-8')).hexdigest(),
                **{key: invoice[key] for key in FIELDS},
                'approved_by': event['actor'], 'approved_at': event['created'],
            })
        return payloads
    finally:
        conn.close()


CONFIRMED_FIELDS = (*FIELDS, 'confirmed_by', 'confirmed_at', 'confirmation_note',
                    'snapshot_sha256', 'payment_status', 'approved_by', 'approved_at')


def delivery_table(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS transcription_deliveries (
        id INTEGER PRIMARY KEY, review_id INTEGER NOT NULL, record_key TEXT NOT NULL,
        started TEXT NOT NULL, finished TEXT, status TEXT NOT NULL,
        message TEXT NOT NULL, payload TEXT NOT NULL)""")


def confirmed_payload(conn, review_id):
    row, invoice, revision, digest = transcription.snapshot(conn, review_id)
    state = transcription.state(conn, review_id)
    if state['status'] != 'confirmed' or state['errors']:
        raise ValueError('原本との確認が済んだ最新の内容だけ送信できます。修正後は再確認してください。')
    confirmation = state['confirmation']
    previous = conn.execute('SELECT record_key FROM transcription_deliveries WHERE review_id=? ORDER BY id LIMIT 1',
                            (review_id,)).fetchone()
    if previous:
        key = previous['record_key']
    else:
        # Preserve the key used by the existing n8n workflow for numbered invoices.
        identity = ([invoice['supplier'], invoice['invoice_number']] if invoice.get('invoice_number')
                    else ['unnumbered', json.loads(row['raw'])])
        key = hashlib.sha256(json.dumps(identity, ensure_ascii=False, separators=(',', ':'),
                                       sort_keys=True).encode()).hexdigest()
    return {'record_key': key, **{field: invoice.get(field) or '' for field in FIELDS},
            'confirmed_by': confirmation['actor'], 'confirmed_at': confirmation['created'],
            'confirmation_note': confirmation['note'], 'snapshot_sha256': digest,
            'payment_status': 'not_approved', 'approved_by': '', 'approved_at': ''}


def load_confirmed_payload(db, review_id):
    with closing(sqlite3.connect(Path(db).resolve().as_uri() + '?mode=rw', uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        with conn:
            conn.execute('BEGIN IMMEDIATE')
            delivery_table(conn)
            return confirmed_payload(conn, review_id)


def deliver_confirmed(db, review_id, url, timeout):
    # Keep a write transaction through delivery: concurrent edits and senders wait.
    # Persist the attempt first so a process crash leaves a trace of uncertain delivery.
    with closing(sqlite3.connect(Path(db).resolve().as_uri() + '?mode=rw', uri=True, timeout=1)) as conn:
        conn.row_factory = sqlite3.Row
        with conn:
            conn.execute('BEGIN IMMEDIATE')
            delivery_table(conn)
            payload = confirmed_payload(conn, review_id)
            attempt = conn.execute("""INSERT INTO transcription_deliveries
                (review_id,record_key,started,status,message,payload) VALUES(?,?,?,?,?,?)""",
                (review_id, payload['record_key'], flow.now(), 'unknown',
                 '送信準備中。結果が残っていない場合はn8nとシートを確認してください。', flow.dump(payload))).lastrowid
        with conn:
            conn.execute('BEGIN IMMEDIATE')
            # An edit may have occurred between the two transactions. Never send stale values.
            if confirmed_payload(conn, review_id) != payload:
                raise ValueError('内容が変更されました。再確認してから送信してください。')
            try:
                send(payload, url, timeout)
                status, message = 'confirmed', 'n8nから請求書・確認情報の一致する応答を確認しました。'
            except Exception as exc:
                status = 'unknown'
                message = '送信結果を確認できません。n8nとシートを確認してから再送してください。 ' + str(exc)[:1200]
            conn.execute('UPDATE transcription_deliveries SET finished=?,status=?,message=? WHERE id=?',
                         (flow.now(), status, message, attempt))
        return {'status': status, 'message': message}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def same_amount(returned, expected):
    if type(returned) not in (int, str, Decimal):
        return False
    if isinstance(returned, str) and not re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", returned):
        return False
    try:
        value = Decimal(returned)
        return value.is_finite() and value == Decimal(expected)
    except InvalidOperation:
        return False


def send(payload, url, timeout):
    request = urllib.request.Request(url, method='POST',
        data=json.dumps(payload, ensure_ascii=False).encode('utf-8'),
        headers={'Content-Type': 'application/json'})
    opener = urllib.request.build_opener(NoRedirect())
    with opener.open(request, timeout=timeout) as response:
        if response.status != 200:
            raise ValueError(f'Unexpected HTTP status {response.status}')
        body = response.read().decode('utf-8')
        result = json.loads(body, parse_float=Decimal)
    items = result if isinstance(result, list) else [result]
    # Immediate webhook acknowledgements must not count as completed writes.
    # Reject ambiguous responses containing more than one row for the key.
    matching = [item for item in items if isinstance(item, dict)
                and item.get("record_key") == payload["record_key"]]
    keys = CONFIRMED_FIELDS if "confirmed_by" in payload else (*FIELDS, "approved_by", "approved_at")
    if len(matching) == 1 and all(
        same_amount(matching[0].get(key), payload[key]) if key == "gross_total"
        else matching[0].get(key) == payload[key]
        for key in keys
    ):
        return json.loads(body)
    raise ValueError('Response did not confirm all invoice and confirmation fields. '
                     'Set Webhook Respond to When Last Node Finishes and '
                     'Response Data to First Entry JSON or All Entries. '
                     'Check n8n Executions and Sheets before retrying.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', type=Path, default=Path('review.sqlite'))
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--id', type=int, help='Review ID of a confirmed transcription')
    group.add_argument('--ledger-id', type=int, help='Legacy PO-approved ledger ID (explicit compatibility mode)')
    parser.add_argument('--url', default=DEFAULT_URL)
    parser.add_argument('--timeout', type=float, default=60)
    parser.add_argument('--send', action='store_true', help='POST data; default is preview only')
    args = parser.parse_args()
    try:
        url = urllib.parse.urlsplit(args.url)
        if url.scheme not in ('http', 'https') or not url.hostname or url.username or url.password:
            raise ValueError('Expected an HTTP(S) webhook URL without embedded credentials')
        if not math.isfinite(args.timeout) or args.timeout <= 0:
            raise ValueError('--timeout must be positive')
        payloads = ([load_confirmed_payload(args.db, args.id)] if args.id is not None
                    else load_payloads(args.db, args.ledger_id))
        if not args.send:
            print(json.dumps(payloads, ensure_ascii=False, indent=2))
            print(f'Preview only: {len(payloads)} invoice(s); add --send to POST.', file=sys.stderr)
            return 0
        for payload in payloads:
            if args.id is not None:
                result = deliver_confirmed(args.db, args.id, args.url, args.timeout)
                if result['status'] != 'confirmed':
                    raise ValueError(result['message'])
            else:
                send(payload, args.url, args.timeout)
            print(f"Confirmed: {payload['invoice_number']} ({payload['record_key']})")
        print(f'Completed: {len(payloads)} invoice(s).')
        return 0
    except (ValueError, KeyError, TypeError, sqlite3.Error, OSError, urllib.error.URLError) as error:
        print(f'ERROR: {error}', file=sys.stderr)
        print('Stopped. A timed-out request may already have written to Sheets; '
              'inspect n8n Executions. Retry sequentially with the same record_key.', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
