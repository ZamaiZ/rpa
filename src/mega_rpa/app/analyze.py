"""Command: check files already downloaded, without opening the Mega."""

from __future__ import annotations

from pathlib import Path

from ..config import AppConfig
from ..documents.review import review_period
from ..errors import ConfigurationError


def run_analysis(config: AppConfig, folder: Path | None) -> int:
    if folder is None:
        periods = sorted(config.download_dir.glob("*_a_*"), key=lambda item: item.stat().st_mtime)
        if not periods:
            raise ConfigurationError("Ainda não há downloads para analisar.")
        folder = periods[-1]
    if not folder.is_dir():
        raise ConfigurationError("A pasta informada não existe.")
    if not review_period(folder, config.extra_holidays):
        print("Nenhuma medição baixada nesta pasta.")
    return 0
