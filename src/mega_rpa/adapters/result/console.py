"""Minimal local result reporter without document content."""

from __future__ import annotations

import json
from typing import TextIO

from ...domain.models import RunResult


class ConsoleResultReporter:
    def __init__(self, stream: TextIO) -> None:
        self.stream = stream

    def report(self, result: RunResult) -> None:
        payload = {
            "run_id": result.run_id,
            "mode": result.mode.value,
            "status": result.status.value,
            "item_id": result.item_id,
            "message": result.message,
            "last_confirmed_stage": result.last_confirmed_stage,
            "error_category": result.error_category.value if result.error_category else None,
            "details": dict(result.details),
        }
        self.stream.write(json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n")
