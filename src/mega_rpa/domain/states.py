"""Fail-closed run state machine."""

from __future__ import annotations

from .models import RunMode, RunStatus
from ..errors import InvalidTransition


_ALLOWED: dict[RunStatus, frozenset[RunStatus]] = {
    RunStatus.RECEIVED: frozenset({RunStatus.ANALYZING, RunStatus.BLOCKED}),
    RunStatus.ANALYZING: frozenset(
        {RunStatus.READY, RunStatus.PENDING, RunStatus.DIVERGENT, RunStatus.BLOCKED}
    ),
    RunStatus.READY: frozenset(
        {RunStatus.EXECUTING, RunStatus.PENDING, RunStatus.DIVERGENT, RunStatus.BLOCKED}
    ),
    RunStatus.EXECUTING: frozenset(
        {
            RunStatus.COMPLETED,
            RunStatus.PENDING,
            RunStatus.DIVERGENT,
            RunStatus.BLOCKED,
            RunStatus.UNCERTAIN,
        }
    ),
    RunStatus.COMPLETED: frozenset(),
    RunStatus.PENDING: frozenset(),
    RunStatus.DIVERGENT: frozenset(),
    RunStatus.BLOCKED: frozenset(),
    RunStatus.UNCERTAIN: frozenset(),
}


def transition(current: RunStatus, target: RunStatus, mode: RunMode) -> None:
    """Raise when a transition is invalid for the current mode/state."""
    if target not in _ALLOWED[current]:
        raise InvalidTransition(f"Transição inválida: {current.value} -> {target.value}.")
    if current is RunStatus.READY and target is RunStatus.EXECUTING and mode is RunMode.DRY_RUN:
        raise InvalidTransition("dry-run não pode iniciar ações de interface.")
