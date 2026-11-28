"""Prepare PDF, PNG and JPEG pages for the same local vision request."""
import base64
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps
from pypdf import PdfReader
from .vision_backend import run

MEDIA_TYPES = {'.pdf': 'application/pdf', '.png': 'image/png',
               '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg'}


def normalized_png(path, max_edge):
    with Image.open(path) as original:
        if original.format not in ('PNG', 'JPEG') or getattr(original, 'n_frames', 1) != 1:
            raise ValueError('Expected a single-frame PNG or JPEG image')
        expected = 'PNG' if Path(path).suffix.lower() == '.png' else 'JPEG'
        if original.format != expected:
            raise ValueError('Image content does not match its file extension')
        picture = ImageOps.exif_transpose(original)
        if max_edge is not None:
            picture.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
        rgba = picture.convert('RGBA')
        background = Image.new('RGBA', rgba.size, 'white')
        background.alpha_composite(rgba)
        output = BytesIO()
        background.convert('RGB').save(output, format='PNG')
        return output.getvalue()


def prepare_pages(source, directory, *, dpi=200, max_edge=2048, max_pages=16):
    source = Path(source).resolve(strict=True)
    if source.suffix.lower() not in MEDIA_TYPES:
        raise ValueError('Supported input formats: PDF, PNG, JPG, JPEG')
    if dpi <= 0 or (max_pages is not None and max_pages <= 0) or (max_edge is not None and max_edge <= 0):
        raise ValueError('DPI, maximum edge and maximum page count must be positive')
    if source.suffix.lower() == '.pdf':
        reader = PdfReader(source)
        if reader.is_encrypted:
            raise ValueError('Encrypted PDFs are unsupported')
        count = len(reader.pages)
        if count == 0 or (max_pages is not None and count > max_pages):
            raise ValueError(f'PDF has {count} pages; maximum is {max_pages}. No pages were sent.')
        prefix = Path(directory) / 'page'
        scale = ['-scale-to', str(max_edge)] if max_edge is not None else []
        run(['pdftoppm', '-r', str(dpi), *scale, '-png', str(source), str(prefix)])
        pages = sorted(Path(directory).glob('page-*.png'), key=lambda p: int(p.stem.split('-')[-1]))
        if len(pages) != count:
            raise ValueError('PDF renderer did not return every page')
    else:
        pages = [source]
    return [normalized_png(page, max_edge) for page in pages]


def encoded_pages(pages):
    return [base64.b64encode(page).decode('ascii') for page in pages]
