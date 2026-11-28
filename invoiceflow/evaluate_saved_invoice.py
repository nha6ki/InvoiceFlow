"""Replay saved extraction; supplemental text comparison never overrides strict results."""
import argparse
import hashlib
import json
from pathlib import Path

from . import review_flow
from . import workflow
from .vision_backend import evaluate


def combined_text(line):
    # Only whitespace is normalized. Keep punctuation, accents, case and word order.
    parts = []
    for key in ('item', 'description'):
        value = line.get(key)
        if value is not None and not isinstance(value, str):
            raise ValueError(f'{key} must be a string or null')
        if value and value.strip():
            parts.append(' '.join(value.split()))
    return ' - '.join(parts)


def assess(reference, predicted):
    normalized, changes = review_flow.normalize(predicted, comma=True)
    raw = evaluate(reference, predicted, include_structure=True)
    decimal = evaluate(reference, normalized, include_structure=True)
    text_rows = []
    for index in range(max(len(reference['lines']), len(predicted['lines']))):
        expected = reference['lines'][index] if index < len(reference['lines']) else None
        actual = predicted['lines'][index] if index < len(predicted['lines']) else None
        expected_text = combined_text(expected) if expected is not None else None
        actual_text = combined_text(actual) if actual is not None else None
        text_rows.append({'row': index + 1, 'reference_text': expected_text,
                          'predicted_text': actual_text,
                          'matches': expected is not None and actual is not None
                          and expected_text == actual_text})
    return {
        'status': 'pass' if not raw else 'mismatch',
        'raw_differences': raw,
        'decimal_normalized_differences': decimal,
        'normalization_changes': changes,
        'text_comparison_rule': 'row-position; whitespace collapsed; item and description joined by literal " - "; no splitting or case folding',
        'combined_text_rows': text_rows,
        'combined_text_matching_rows': sum(row['matches'] for row in text_rows),
        'combined_text_total_rows': len(text_rows),
        'note': 'Supplemental text matches do not establish correct field separation, line identity, approval eligibility or general extraction accuracy.',
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prediction', type=Path, required=True)
    parser.add_argument('--reference-pdf', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.resolve() in (args.prediction.resolve(), args.reference_pdf.resolve()):
        parser.error('Output must differ from inputs')
    prediction = json.loads(args.prediction.read_text(encoding='utf-8'))
    reference = workflow.reference_invoice(args.reference_pdf, include_structure=True)
    report = assess(reference, prediction)
    report['prediction'] = str(args.prediction)
    report['prediction_sha256'] = hashlib.sha256(args.prediction.read_bytes()).hexdigest()
    report['reference_pdf'] = str(args.reference_pdf)
    report['reference_sha256'] = hashlib.sha256(args.reference_pdf.read_bytes()).hexdigest()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
