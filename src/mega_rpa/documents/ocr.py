"""Local OCR interface and the RapidOCR implementation for scanned PDFs."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Protocol


class OcrEngine(Protocol):
    def extract_page(self, path: Path, page_number: int) -> str: ...


_DPI = 150


def _boxes_to_text(boxes) -> str:
    """Rebuild the text layer order of a form: each label followed by the value under it.

    Forms such as the DANFSe print a label above its value, in columns. Plain reading
    order would put the three labels of a row before their three values.
    """
    # Boxes of one printed row differ by a pixel or two in height: group them, then go left to right.
    ordered, row, row_y = [], [], None
    for box in sorted(boxes, key=lambda b: b.y):
        if row and box.y - row_y > 0.6 * box.height:
            ordered += sorted(row, key=lambda b: b.x)
            row = []
        if not row:
            row_y = box.y
        row.append(box)
    items = ordered + sorted(row, key=lambda b: b.x)
    left = {id(b): b.x - b.width // 2 for b in items}
    used: set[int] = set()
    lines: list[str] = []
    for box in items:
        if id(box) in used:
            continue
        used.add(id(box))
        lines.append(box.text)
        below = [
            other
            for other in items
            if id(other) not in used
            and 0 < other.y - box.y <= 1.9 * max(box.height, other.height)
            and abs(left[id(other)] - left[id(box)]) <= 0.7 * box.height
        ]
        if below:
            nearest = min(below, key=lambda other: other.y)
            used.add(id(nearest))
            lines.append(nearest.text)
    return "\n".join(lines)


# The Windows engine reads the form separators "/" as "1" or "I" in these fixed labels.
_LABEL_FIXES = (
    (re.compile(r"CNPJ\s+[1Il]\s+CPF\s+[1Il]\s+NIF"), "CNPJ / CPF / NIF"),
    (re.compile(r"(PRESTADOR|TOMADOR)\s+[1Il]\s+(FORNECEDOR|ADQUIRENTE)"), r"\1 / \2"),
    (re.compile(r"Nome\s+[1Il]\s+Nome\s+Empresarial"), "Nome / Nome Empresarial"),
    (re.compile(r"(VALOR DA OPERA.{1,2}O)\s+[1Il]\s+(SERVI.{1,2}O)"), r"\1 / \2"),
)


def _fix_labels(text: str) -> str:
    for pattern, replacement in _LABEL_FIXES:
        text = pattern.sub(replacement, text)
    return text


def read_boxes(image):
    """Text boxes of a BGR image: Windows OCR (fast) or, without it, RapidOCR."""
    from ..adapters.mega import vision, winocr

    if winocr.available():
        return [
            vision.Box(text, int((l + r) / 2), int((t + b) / 2), int(r - l), int(b - t))
            for text, l, t, r, b in winocr.read(image)
        ]
    return vision.read_text(image, upscale=False)


def render_strip(page, top: float = 0.0, bottom: float = 1.0, dpi: int = _DPI):
    """BGR image of the horizontal band of a page between two fractions of its height."""
    import cv2
    import numpy as np
    import pymupdf

    rect = page.rect
    clip = pymupdf.Rect(rect.x0, rect.y0 + rect.height * top, rect.x1, rect.y0 + rect.height * bottom)
    pixmap = page.get_pixmap(dpi=dpi, clip=clip, colorspace=pymupdf.csRGB, alpha=False)
    image = np.frombuffer(pixmap.samples, np.uint8).reshape(pixmap.height, pixmap.width, 3)
    return cv2.cvtColor(image, cv2.COLOR_RGB2BGR)


def read_strip(page, top: float, bottom: float) -> str:
    """OCR of one band of a page; much cheaper than the whole page."""
    return _fix_labels(_boxes_to_text(read_boxes(render_strip(page, top, bottom))))


class PdfOcrEngine:
    """Renders the page and reads it offline: Windows OCR (fast) or, without it, RapidOCR."""

    def extract_page(self, path: Path, page_number: int) -> str:
        import pymupdf

        with pymupdf.open(path) as document:
            image = render_strip(document[page_number - 1])
        return _fix_labels(_boxes_to_text(read_boxes(image)))
