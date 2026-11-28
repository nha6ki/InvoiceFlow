"""Confirmation is not approval; edits invalidate exported evidence."""
import copy
import csv
import io
import json
from pathlib import Path
import tempfile
import unittest

from invoiceflow import review_flow as flow
from invoiceflow import review_ui as ui
from invoiceflow import transcription as t
class TranscriptionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = flow.connect(':memory:')
        self.addCleanup(self.db.close)
        self.invoice = {'invoice_number': 'X1', 'supplier': 'Example', 'issue_date': '2026-01-01',
                        'currency': 'EUR', 'po_number': None, 'gross_total': '12',
                        'lines': [{'line_id': '1', 'item': 'Service', 'quantity': '1', 'unit_price': '10', 'line_total': '10'}]}
        p = Path(self.temp.name) / 'invoice.json'
        p.write_text(json.dumps(self.invoice))
        self.ident = flow.ingest(self.db, p, {'matching':'review_only','lines':[]}, False)['id']

    def body(self):
        d = ui.detail(self.db, self.ident)
        return {'invoice': d['current'], 'revision': d['transcription']['revision'],
                'actor': 'Tester', 'note': 'Compared with source', 'source_checked': True, 'exceptions_checked': True}

    def test_no_po_confirmation_and_export_do_not_approve(self):
        status = t.confirm(self.db, self.ident, self.body())
        self.assertEqual(status['status'], 'confirmed')
        self.assertEqual(status['matching'], 'unavailable')
        self.assertEqual(status['payment'], 'not_approved')
        export = t.export_csv(self.db, self.ident, status['revision'])
        row = next(csv.DictReader(io.StringIO(export['csv'])))
        self.assertEqual(row['gross_total'], '12')
        self.assertEqual(row['line_amount_excl_tax'], '10')
        self.assertEqual(row['payment_status'], 'not_approved')
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM ledger').fetchone()[0], 0)
        self.assertEqual(flow.approve(self.db,self.ident,'Tester','No PO')['status'], 'needs_review')
        self.assertEqual(ui.detail(self.db,self.ident)['raw'], self.invoice)

    def test_unconfirmed_export_and_false_attestation_rejected(self):
        with self.assertRaises(ValueError): t.export_csv(self.db,self.ident,1)
        body = self.body();body['source_checked'] = False
        with self.assertRaises(ValueError): t.confirm(self.db,self.ident,body)

    def test_edit_revert_and_stale_confirmation(self):
        body = self.body();t.confirm(self.db,self.ident,body)
        changed = copy.deepcopy(self.invoice);changed['gross_total'] = '13'
        flow.save_draft(self.db,self.ident,'Tester','Correction',changed,self.invoice)
        self.assertEqual(t.state(self.db,self.ident)['status'],'unconfirmed')
        with self.assertRaises(ValueError): t.confirm(self.db,self.ident,body)
        with self.assertRaises(ValueError): t.export_csv(self.db,self.ident,body['revision'])
        flow.save_draft(self.db,self.ident,'Tester','Revert',self.invoice,changed)
        self.assertEqual(t.state(self.db,self.ident)['status'],'unconfirmed')
        t.confirm(self.db,self.ident,self.body())
        self.assertEqual(t.state(self.db,self.ident)['status'],'confirmed')

    def test_confirm_is_idempotent(self):
        body=self.body();t.confirm(self.db,self.ident,body);t.confirm(self.db,self.ident,body)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM events WHERE action='confirm_transcription'").fetchone()[0],1)

    def test_missing_price_requires_ack_and_stays_missing(self):
        changed=copy.deepcopy(self.invoice);changed['lines'][0]['unit_price']=None
        flow.save_draft(self.db,self.ident,'Tester','Not printed',changed,self.invoice)
        body=self.body();body['exceptions_checked']=False
        with self.assertRaises(ValueError): t.confirm(self.db,self.ident,body)
        body['exceptions_checked']=True;t.confirm(self.db,self.ident,body)
        row=next(csv.DictReader(io.StringIO(t.export_csv(self.db,self.ident,body['revision'])['csv'])))
        self.assertEqual(row['unit_price_excl_tax'],'')

    def test_invalid_number_never_confirmed(self):
        changed=copy.deepcopy(self.invoice);changed['gross_total']='12,00'
        flow.save_draft(self.db,self.ident,'Tester','Unnormalized',changed,self.invoice)
        with self.assertRaises(ValueError): t.confirm(self.db,self.ident,self.body())

    def test_discount_is_warning_not_recalculated(self):
        changed=copy.deepcopy(self.invoice);changed['lines'][0]['line_total']='9'
        flow.save_draft(self.db,self.ident,'Tester','Source discount',changed,self.invoice)
        state=t.confirm(self.db,self.ident,self.body())
        self.assertTrue(state['warnings'])
        row=next(csv.DictReader(io.StringIO(t.export_csv(self.db,self.ident,state['revision'])['csv'])))
        self.assertEqual(row['line_amount_excl_tax'],'9')

    def test_csv_injection_and_negative_amount(self):
        changed=copy.deepcopy(self.invoice);changed['lines'][0]['item']='=HYPERLINK("bad")';changed['lines'][0]['line_total']='-10'
        flow.save_draft(self.db,self.ident,'Tester','Source',changed,self.invoice)
        state=t.confirm(self.db,self.ident,self.body())
        row=next(csv.DictReader(io.StringIO(t.export_csv(self.db,self.ident,state['revision'])['csv'])))
        self.assertTrue(row['item'].startswith("'="))
        self.assertEqual(row['line_amount_excl_tax'],'-10')

    def test_duplicate_requires_explicit_ack(self):
        other=copy.deepcopy(self.invoice);other['gross_total']='14'
        p=Path(self.temp.name)/'other.json';p.write_text(json.dumps(other))
        flow.ingest(self.db,p,{'matching':'review_only','lines':[]},False)
        body=self.body();body['exceptions_checked']=False
        with self.assertRaises(ValueError):t.confirm(self.db,self.ident,body)
        body['exceptions_checked']=True;t.confirm(self.db,self.ident,body)
        payload=json.loads(self.db.execute("SELECT payload FROM events WHERE action='confirm_transcription'").fetchone()[0])
        self.assertEqual(len(payload['possible_duplicate_review_ids']),1)
