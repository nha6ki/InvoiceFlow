import copy
import unittest

from invoiceflow.evaluate_saved_invoice import assess, combined_text


class SavedEvaluationTests(unittest.TestCase):
    def setUp(self):
        self.reference = {
            'invoice_number': 'TEST', 'issue_date': '2025-01-01',
            'supplier': 'Vendor', 'currency': 'EUR', 'po_number': 'PO',
            'gross_total': '25.00', 'lines': [{
                'line_id': '1', 'item': 'LIVRE-JOUET', 'description': 'MA PETITE HISTOIRE',
                'quantity': '1', 'unit_price': '25.00', 'line_total': '25.00',
                'line_type': 'GROUP', 'parent_line_id': None}]}

    def test_merged_text_does_not_override_strict_failure(self):
        prediction = copy.deepcopy(self.reference)
        prediction['lines'][0].update(item='LIVRE-JOUET - MA PETITE HISTOIRE', description=None)
        original = copy.deepcopy(prediction)
        report = assess(self.reference, prediction)
        self.assertEqual(report['decimal_normalized_differences'], ['line[1].item', 'line[1].description'])
        self.assertEqual(report['status'], 'mismatch')
        self.assertEqual(report['combined_text_matching_rows'], 1)
        self.assertEqual(prediction, original)

    def test_text_loss_and_reordering_remain_visible(self):
        prediction = copy.deepcopy(self.reference)
        prediction['lines'][0]['description'] = 'HISTOIRE PETITE MA'
        self.assertEqual(assess(self.reference, prediction)['combined_text_matching_rows'], 0)

    def test_extra_and_missing_rows_count_as_mismatches(self):
        for count in (0, 2):
            prediction = copy.deepcopy(self.reference)
            prediction['lines'] *= count
            report = assess(self.reference, prediction)
            self.assertIn('line_count', report['raw_differences'])
            self.assertFalse(report['combined_text_rows'][-1]['matches'])

    def test_numeric_and_structure_errors_are_not_hidden(self):
        prediction = copy.deepcopy(self.reference)
        prediction['lines'][0].update(unit_price=None, parent_line_id='9')
        report = assess(self.reference, prediction)
        self.assertIn('line[1].unit_price', report['decimal_normalized_differences'])
        self.assertIn('line[1].parent_line_id', report['decimal_normalized_differences'])
        self.assertEqual(report['combined_text_matching_rows'], 1)

    def test_only_whitespace_normalized(self):
        self.assertEqual(combined_text({'item': ' A-B  ', 'description': ' C\nD '}), 'A-B - C D')
        self.assertNotEqual(combined_text({'item': 'A-B'}), combined_text({'item': 'A B'}))
        with self.assertRaises(ValueError):
            combined_text({'item': 3})


if __name__ == '__main__':
    unittest.main()
