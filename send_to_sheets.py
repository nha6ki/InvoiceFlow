"""Send approved ledger entries to an n8n Google Sheets upsert workflow."""
import argparse
from decimal import Decimal, InvalidOperation
import re
import hashlib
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
    keys = (*FIELDS, "approved_by", "approved_at")
    if len(matching) == 1 and all(
        same_amount(matching[0].get(key), payload[key]) if key == "gross_total"
        else matching[0].get(key) == payload[key]
        for key in keys
    ):
        return json.loads(body)
    raise ValueError('Response did not confirm all invoice and approval fields. '
                     'Set Webhook Respond to When Last Node Finishes and '
                     'Response Data to First Entry JSON or All Entries. '
                     'Check n8n Executions and Sheets before retrying.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', type=Path, default=Path('review.sqlite'))
    parser.add_argument('--id', type=int, help='Ledger ID; omit to send all registered entries')
    parser.add_argument('--url', default=DEFAULT_URL)
    parser.add_argument('--timeout', type=float, default=60)
    parser.add_argument('--send', action='store_true', help='POST data; default is preview only')
    args = parser.parse_args()
    try:
        url = urllib.parse.urlsplit(args.url)
        if url.scheme not in ('http', 'https') or not url.hostname or url.username or url.password:
            raise ValueError('Expected an HTTP(S) webhook URL without embedded credentials')
        if args.timeout <= 0:
            raise ValueError('--timeout must be positive')
        payloads = load_payloads(args.db, args.id)
        if not args.send:
            print(json.dumps(payloads, ensure_ascii=False, indent=2))
            print(f'Preview only: {len(payloads)} invoice(s); add --send to POST.', file=sys.stderr)
            return 0
        for payload in payloads:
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
