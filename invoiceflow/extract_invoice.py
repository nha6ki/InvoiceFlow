"""Extract one PDF, PNG or JPEG with local Ollama and retain its source for review."""
import argparse
import hashlib
import json
import logging
from pathlib import Path
import shutil
import tempfile
from . import workflow
from . import review_flow
import time
from urllib.request import Request, urlopen
from uuid import uuid4

from .document_input import MEDIA_TYPES, encoded_pages, prepare_pages
from .vision_backend import evaluate, ollama_extract


def extract(source, output, *, model='qwen3.5:9b-q8_0', endpoint='http://127.0.0.1:11434',
            dpi=200, max_edge=2048, max_pages=16, num_ctx=8192, num_predict=4096,
            timeout=300, reference=None, reference_pdf=None, line_structure=False):
    if reference is not None and reference_pdf is not None:
        raise ValueError("Choose one reference source")
    source = Path(source).resolve(strict=True)
    if source.suffix.lower() not in MEDIA_TYPES:
        raise ValueError('Supported input formats: PDF, PNG, JPG, JPEG')
    folder = Path(output).resolve() / (source.stem + '-' + uuid4().hex[:12])
    folder.mkdir(parents=True)
    original = folder / ('original' + source.suffix.lower())
    shutil.copyfile(source, original)
    digest = hashlib.sha256(original.read_bytes()).hexdigest()
    report = {'source_name': source.name, 'sha256': digest, 'model': model,
              'dpi': dpi, 'max_edge': max_edge, 'max_pages': max_pages,
              'num_ctx': num_ctx, 'num_predict': num_predict, 'think': False,
              'line_structure': line_structure, 'status': 'running'}
    started = time.monotonic()
    try:
        with tempfile.TemporaryDirectory() as directory:
            pages = prepare_pages(original, directory, dpi=dpi, max_edge=max_edge, max_pages=max_pages)
        report['page_count'] = len(pages)
        request = Request(endpoint.rstrip('/') + '/api/show',
                          data=json.dumps({'model': model}).encode(),
                          headers={'Content-Type': 'application/json'})
        with urlopen(request, timeout=30) as response:
            capabilities = json.load(response).get('capabilities', [])
        if 'vision' not in capabilities:
            raise ValueError('Model does not advertise vision capability')
        result = ollama_extract('', model, endpoint, images=encoded_pages(pages), think=False,
                                raw_path=folder / 'invoice.stream.jsonl', timeout=timeout,
                                num_ctx=num_ctx, num_predict=num_predict, line_structure=line_structure)
        (folder / 'invoice.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        metadata = {'file': original.name, 'sha256': digest,
                    'media_type': MEDIA_TYPES[source.suffix.lower()], 'page_count': len(pages)}
        (folder / 'invoice.source.json').write_text(json.dumps(metadata, indent=2), encoding='utf-8')
        report['status'] = 'extracted'
        if reference or reference_pdf:
            # Ground truth is read after inference and never enters the vision request.
            truth = (workflow.reference_invoice(Path(reference_pdf), include_structure=line_structure)
                     if reference_pdf else json.loads(Path(reference).read_text(encoding='utf-8')))
            report['differences'] = evaluate(truth, result, include_structure=line_structure)
            normalized, changes = review_flow.normalize(result, comma=True)
            report['decimal_normalized_differences'] = evaluate(truth, normalized, include_structure=line_structure)
            report['normalization_changes'] = changes
            report['status'] = 'pass' if not report['differences'] else 'mismatch'
        return folder
    except KeyboardInterrupt:
        report['status'] = 'interrupted'
        raise
    except Exception as exc:
        report.update(status='error', error=f'{type(exc).__name__}: {exc}')
        raise
    finally:
        report['elapsed_seconds'] = round(time.monotonic() - started, 2)
        (folder / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        logging.info('Extraction report: %s', folder / 'report.json')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--output', type=Path, default=Path('vision-results-inputs'))
    parser.add_argument('--model', default='qwen3.5:9b-q8_0')
    parser.add_argument('--endpoint', default='http://127.0.0.1:11434')
    parser.add_argument('--dpi', type=int, default=200)
    parser.add_argument('--max-edge', type=int, default=2048)
    parser.add_argument('--max-pages', type=int, default=16)
    parser.add_argument('--num-ctx', type=int, default=8192)
    parser.add_argument('--num-predict', type=int, default=4096)
    parser.add_argument('--timeout', type=float, default=300)
    parser.add_argument('--line-structure', action='store_true', help='Extract description, line type and parent ID')
    parser.add_argument('--reference-pdf', type=Path, help='Optional Factur-X PDF for evaluation after inference')
    parser.add_argument('--reference', type=Path, help='Optional independently checked invoice JSON')
    args = parser.parse_args()
    if min(args.dpi, args.max_edge, args.max_pages, args.num_ctx, args.num_predict, args.timeout) <= 0:
        parser.error('All numeric options must be positive')
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    options = vars(args).copy()
    source = options.pop('input')
    try:
        folder = extract(source, **options)
    except (OSError, ValueError, RuntimeError) as exc:
        parser.exit(1, f'Extraction failed: {exc}\n')
    print(folder / 'invoice.stream.jsonl')


if __name__ == '__main__':
    main()
