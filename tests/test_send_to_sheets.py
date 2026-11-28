from contextlib import closing as _resource_closing
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch, MagicMock

from invoiceflow import send_to_sheets as s
class SenderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / 'review.sqlite'
        self.invoice = dict(invoice_number='F202500003', issue_date='2025-07-01',
                            supplier='LE VENDEUR', currency='EUR', gross_total='12000.00',
                            po_number='PO202525478', lines=[])
        with _resource_closing(sqlite3.connect(self.db)) as c, c:
            c.executescript('''CREATE TABLE reviews(id INTEGER, status TEXT);
                CREATE TABLE ledger(id INTEGER, review_id INTEGER, supplier TEXT, invoice_number TEXT, invoice TEXT);
                CREATE TABLE events(id INTEGER, review_id INTEGER, action TEXT, actor TEXT, created TEXT, payload TEXT);''')
            c.execute("INSERT INTO reviews VALUES(1,'registered')")
            c.execute('INSERT INTO ledger VALUES(1,1,?,?,?)',
                      ('LE VENDEUR', 'F202500003', json.dumps(self.invoice)))
            c.execute("INSERT INTO events VALUES(1,1,'approve',?,?,?)",
                      ('haruki', '2026-11-26T21:51:28+00:00', json.dumps({'after': self.invoice})))

    def tearDown(self):
        self.temp.cleanup()

    def test_approval_metadata_and_stable_key(self):
        p = s.load_payloads(self.db, 1)[0]
        self.assertEqual(p['approved_by'], 'haruki')
        self.assertEqual(p['approved_at'], '2026-11-26T21:51:28+00:00')
        self.assertEqual(p['record_key'], '24dc8b706a84f59dce0241b33b1d786111ab18abe269cba66b3185ef7bd753e6')
        self.assertEqual(s.load_payloads(self.db, 1), [p])

    def test_unapproved_and_altered_records_blocked(self):
        with _resource_closing(sqlite3.connect(self.db)) as c, c:
            c.execute("UPDATE reviews SET status='needs_review'")
        with self.assertRaises(ValueError):
            s.load_payloads(self.db)
        with _resource_closing(sqlite3.connect(self.db)) as c, c:
            c.execute("UPDATE reviews SET status='registered'")
            self.invoice['gross_total'] = '13000.00'
            c.execute('UPDATE ledger SET invoice=?', (json.dumps(self.invoice),))
        with self.assertRaises(ValueError):
            s.load_payloads(self.db)

    def test_missing_db_not_created(self):
        missing = self.db.parent / 'missing.sqlite'
        with self.assertRaises(sqlite3.OperationalError):
            s.load_payloads(missing)
        self.assertFalse(missing.exists())

    def test_response_requires_completed_sheet_fields(self):
        p = s.load_payloads(self.db)[0]
        for body, accepted in [({'message': 'Workflow was started'}, False),
                               ({**p, 'approved_by': ''}, False),
                               ({**p, 'currency': 'USD'}, False),
                               ({**p, 'gross_total': 999}, False),
                               ({**p, 'gross_total': True}, False),
                               ({**p, 'po_number': 'wrong'}, False),
                               ({**p, 'issue_date': '07/01/2025'}, False),
                               ({**p, 'gross_total': 12000}, True),
                               ({**p, 'gross_total': 12000.0}, True),
                               (p, True), ([p], True), ([p, {**p, 'po_number': 'wrong'}], False)]:
            response = MagicMock()
            response.__enter__.return_value = response
            response.status = 200
            response.read.return_value = json.dumps(body).encode()
            with patch.object(s.urllib.request, 'build_opener') as build:
                build.return_value.open.return_value = response
                if accepted:
                    self.assertEqual(s.send(p, s.DEFAULT_URL, 5), body)
                else:
                    with self.assertRaises(ValueError):
                        s.send(p, s.DEFAULT_URL, 5)


if __name__ == '__main__':
    unittest.main()
