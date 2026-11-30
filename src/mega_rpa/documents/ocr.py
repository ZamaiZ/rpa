"""Local OCR interface; implementations must be configured explicitly."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol


class OcrEngine(Protocol):
    def extract_page(self, path: Path, page_number: int) -> str: ...
