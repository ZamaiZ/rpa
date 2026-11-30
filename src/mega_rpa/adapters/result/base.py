"""Result delivery interface; this phase only reports to the local console."""

from __future__ import annotations

from typing import Protocol

from ...domain.models import RunResult


class ResultReporter(Protocol):
    def report(self, result: RunResult) -> None: ...
