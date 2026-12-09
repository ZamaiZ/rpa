"""Collect files that the remote session hands to the browser (\\\\tsclient\\WebFile)."""

from __future__ import annotations

import re
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import Download, Page

from ..errors import BrowserAutomationError
from ..observability import runlog
from .session import BrowserSession


def safe_file_name(name: str) -> str:
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(". ") or "arquivo"


def save_download(download: Download, folder: Path, name: str | None = None) -> Path:
    """Save without ever overwriting an existing file."""
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / safe_file_name(name or download.suggested_filename)
    if target.exists():
        target = target.with_stem(f"{target.stem}-{datetime.now():%H%M%S%f}")
    download.save_as(target)
    return target


class DownloadCollector:
    def __init__(self, session: BrowserSession) -> None:
        self.session = session
        self.pending: list[Download] = []
        for page in session.pages:
            self._watch(page)
        session.context.on("page", self._watch)

    def _watch(self, page: Page) -> None:
        page.on("download", self._receive)

    def _receive(self, download: Download) -> None:
        # Playwright cannot register a built-in such as list.append as a handler.
        self.pending.append(download)

    def next(self, *, timeout_seconds: int = 60) -> Download:
        started = time.monotonic()
        deadline = started + timeout_seconds
        runlog.event("download:esperar", limite_s=timeout_seconds)
        while not self.pending:
            if time.monotonic() >= deadline:
                runlog.event("download:timeout", level="ERRO", segundos=timeout_seconds)
                raise BrowserAutomationError(
                    f"O download não chegou ao navegador em {timeout_seconds} segundos."
                )
            # Playwright only delivers events while one of its calls is running.
            self.session.pages[-1].wait_for_timeout(500)
        download = self.pending.pop(0)
        runlog.account("espera download", time.monotonic() - started)
        runlog.event("download:chegou", nome=download.suggested_filename, segundos=round(time.monotonic() - started, 2))
        return download
