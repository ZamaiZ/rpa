"""PDF text extraction with per-page provenance and a separate OCR boundary."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

from ..errors import DocumentError
from .ocr import OcrEngine


@dataclass(frozen=True, slots=True)
class DocumentPage:
    page_number: int
    text: str
    method: str
    needs_ocr: bool
    sufficiency_unknown: bool


@dataclass(frozen=True, slots=True)
class DocumentContent:
    file_name: str
    sha256: str
    pages: tuple[DocumentPage, ...]

    @property
    def needs_ocr(self) -> tuple[int, ...]:
        return tuple(page.page_number for page in self.pages if page.needs_ocr)

    @property
    def sufficiency_unknown(self) -> tuple[int, ...]:
        return tuple(page.page_number for page in self.pages if page.sufficiency_unknown)


def extract_pdf(path: Path, ocr_engine: OcrEngine | None = None) -> DocumentContent:
    """Read native PDF text and request OCR only when a page has no text layer."""
    path = path.expanduser().resolve()
    if not path.is_file():
        raise DocumentError("O arquivo PDF não existe ou não é um arquivo.")
    try:
        with path.open("rb") as source:
            file_sha256 = hashlib.file_digest(source, "sha256").hexdigest()
    except OSError as exc:
        raise DocumentError("Não foi possível calcular a referência do PDF.") from exc
    try:
        import pymupdf
    except ImportError as exc:
        raise DocumentError("PyMuPDF não está instalado neste ambiente.") from exc

    pages: list[DocumentPage] = []
    try:
        with pymupdf.open(path) as document:
            if document.is_encrypted:
                raise DocumentError("PDF protegido por senha não pode ser processado.")
            for index, page in enumerate(document, start=1):
                text = page.get_text("text")
                if not text.strip():
                    if ocr_engine is None:
                        pages.append(
                            DocumentPage(index, "", "none", needs_ocr=True, sufficiency_unknown=False)
                        )
                    else:
                        ocr_text = ocr_engine.extract_page(path, index)
                        pages.append(
                            DocumentPage(index, ocr_text, "ocr", needs_ocr=False, sufficiency_unknown=False)
                        )
                else:
                    pages.append(
                        DocumentPage(
                            index,
                            text,
                            "text",
                            needs_ocr=False,
                            sufficiency_unknown=True,
                        )
                    )
    except DocumentError:
        raise
    except Exception as exc:
        raise DocumentError(f"Falha ao ler PDF ({exc.__class__.__name__}).") from exc
    return DocumentContent(path.name, file_sha256, tuple(pages))
