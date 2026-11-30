"""Interface contract for a future, approved Mega UI adapter."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True, slots=True)
class PlannedAction:
    name: str
    metadata: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class UiSnapshot:
    state: str
    confirmed: bool
    reference: str | None = None


class UiCallError(Exception):
    def __init__(self, message: str, *, effect_may_have_been_sent: bool) -> None:
        super().__init__(message)
        self.effect_may_have_been_sent = effect_may_have_been_sent


class MegaUi(Protocol):
    def inspect(self) -> UiSnapshot: ...

    def perform(self, action: PlannedAction) -> UiSnapshot: ...
