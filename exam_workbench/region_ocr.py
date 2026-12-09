"""Lightweight user-side PDF region text/OCR extractor (zero mandatory admin_platform dependency)."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import sys
from typing import Any

import fitz

from .core.paths import PROJECT_ROOT


@dataclass
class RegionExtractResult:
    data: dict[str, Any] | None
    raw_text: str
    extractor: str


def _extract_pymupdf_lines(pdf_path: Path) -> str:
    pages_text: list[str] = []
    with fitz.open(pdf_path) as doc:
        for page in doc:
            text = (page.get_text('text') or '').strip()
            if text:
                pages_text.append(text)
    return '\n\n'.join(pages_text)


def _extract_rapidocr_lines(pdf_path: Path) -> str:
    from rapidocr_onnxruntime import RapidOCR

    engine = RapidOCR()
    pages_text: list[str] = []
    with fitz.open(pdf_path) as doc:
        for page in doc:
            pix = page.get_pixmap(matrix=fitz.Matrix(2.0, 2.0), alpha=False)
            result, _ = engine(pix.tobytes('png'))
            if not result:
                continue
            lines = [str(item[1]).strip() for item in result if len(item) >= 2 and str(item[1]).strip()]
            if lines:
                pages_text.append('\n'.join(lines))
    return '\n\n'.join(pages_text)


def _try_optional_admin_structurer(pdf_path: Path, *, part: str, level: str, strategy: str) -> RegionExtractResult | None:
    admin_root = PROJECT_ROOT / 'admin_platform'
    if not (admin_root / 'backend' / 'services' / 'pdf_extractor' / '__init__.py').is_file():
        return None
    admin_str = str(admin_root)
    added = False
    if admin_str not in sys.path:
        sys.path.insert(0, admin_str)
        added = True
    try:
        from backend.services.pdf_extractor import extract_part_from_pdf

        res = extract_part_from_pdf(pdf_path, part=part, level=level, strategy=strategy)
        return RegionExtractResult(data=res.data, raw_text=res.raw_text, extractor=res.extractor)
    except Exception:
        return None
    finally:
        if added and admin_str in sys.path:
            try:
                sys.path.remove(admin_str)
            except ValueError:
                pass


def extract_part_from_regions(
    pdf_path: Path,
    *,
    part: str,
    level: str = 'cet4',
    strategy: str = 'rapidocr',
) -> RegionExtractResult:
    """Extract cropped PDF regions, preferring optional structurer when present and falling back to lightweight PyMuPDF/RapidOCR."""
    structured = _try_optional_admin_structurer(pdf_path, part=part, level=level, strategy=strategy)
    if structured is not None:
        return structured

    if strategy == 'pymupdf':
        raw_text = _extract_pymupdf_lines(pdf_path)
        return RegionExtractResult(data=None, raw_text=raw_text, extractor='pymupdf')

    raw_text = _extract_rapidocr_lines(pdf_path)
    return RegionExtractResult(data=None, raw_text=raw_text, extractor='rapidocr')
