"""Input interface used by the local application layer."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from ..domain.models import WorkItem


class IntakeSource(Protocol):
    def load(self, input_path: Path) -> WorkItem: ...
