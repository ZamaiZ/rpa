"""Typed values used by intake, validation and execution."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import Enum
from pathlib import Path
from typing import Mapping


class RunMode(str, Enum):
    DRY_RUN = "dry-run"
    SIMULATED = "simulated"
    SUPERVISED = "supervised"


class RunStatus(str, Enum):
    RECEIVED = "recebido"
    ANALYZING = "em_analise"
    READY = "pronto"
    EXECUTING = "executando"
    COMPLETED = "concluido"
    PENDING = "pendente"
    DIVERGENT = "divergente"
    BLOCKED = "bloqueado"
    UNCERTAIN = "incerto"


class ErrorCategory(str, Enum):
    INPUT = "entrada"
    DOCUMENT = "documento"
    VALIDATION = "validacao"
    SESSION = "sessao"
    INTERFACE = "interface"
    PERSISTENCE = "persistencia"
    UNCERTAIN = "resultado_incerto"
    CONFIGURATION = "configuracao"


@dataclass(frozen=True, slots=True)
class SourceRef:
    file_name: str
    page_number: int | None = None
    method: str = "provided"


@dataclass(frozen=True, slots=True)
class FieldValue:
    name: str
    value: str | int | Decimal | date | None
    raw_value: str | None = None
    source: SourceRef | None = None


@dataclass(frozen=True, slots=True)
class WorkItem:
    item_id: str
    fields: Mapping[str, FieldValue] = field(default_factory=dict)
    document_paths: tuple[Path, ...] = ()


@dataclass(frozen=True, slots=True)
class ValidationIssue:
    code: str
    field_name: str | None
    message: str


@dataclass(frozen=True, slots=True)
class RunResult:
    run_id: str
    mode: RunMode
    status: RunStatus
    item_id: str
    message: str
    last_confirmed_stage: str | None = None
    error_category: ErrorCategory | None = None
    details: Mapping[str, object] = field(default_factory=dict)
