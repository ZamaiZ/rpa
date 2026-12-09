"""Minimal SQLite execution ledger with business-key idempotency."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from collections.abc import Sequence

from ..domain.models import ErrorCategory, RunMode, RunStatus
from ..domain.states import transition as validate_transition
from ..errors import DuplicateRunError
from .db import open_database, open_database_readonly


@dataclass(frozen=True, slots=True)
class StoredRun:
    run_id: str
    mode: RunMode
    item_id: str
    status: RunStatus
    created_at: str
    updated_at: str
    last_confirmed_stage: str | None
    error_category: ErrorCategory | None


def make_idempotency_key(parts: Sequence[str]) -> str:
    """Return a digest of configured stable parts without storing their raw values."""
    if not parts or any(not isinstance(part, str) or not part.strip() for part in parts):
        raise ValueError("A chave de idempotência exige ao menos um valor de texto não vazio.")
    canonical = json.dumps(list(parts), ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _now() -> str:
    return datetime.now(UTC).isoformat()


class RunLedger:
    def __init__(self, database_path: Path) -> None:
        self.database_path = database_path

    def create(
        self,
        mode: RunMode,
        item_id: str,
        idempotency_key_hash: str | None = None,
    ) -> str:
        run_id = str(uuid.uuid4())
        now = _now()
        if idempotency_key_hash is not None and (
            len(idempotency_key_hash) != 64
            or any(character not in "0123456789abcdef" for character in idempotency_key_hash)
        ):
            raise ValueError("A chave de idempotência precisa ser um hash SHA-256 hexadecimal.")
        key_hash = idempotency_key_hash if mode is RunMode.SUPERVISED else None
        try:
            with open_database(self.database_path) as connection:
                connection.execute(
                    """INSERT INTO runs
                       (run_id, mode, item_id, business_key_hash, status, created_at, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (run_id, mode.value, item_id, key_hash, RunStatus.RECEIVED.value, now, now),
                )
                connection.execute(
                    """INSERT INTO run_events
                       (run_id, from_status, to_status, occurred_at)
                       VALUES (?, NULL, ?, ?)""",
                    (run_id, RunStatus.RECEIVED.value, now),
                )
        except sqlite3.IntegrityError as exc:
            if key_hash is not None:
                raise DuplicateRunError("A chave de idempotência supervisionada já existe.") from exc
            raise
        return run_id

    def transition(
        self,
        run_id: str,
        status: RunStatus,
        stage: str | None = None,
        category: ErrorCategory | None = None,
        *,
        confirmed: bool = True,
    ) -> None:
        now = _now()
        with open_database(self.database_path) as connection:
            row = connection.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
            if row is None:
                raise KeyError(f"Execução local não encontrada: {run_id}.")
            current = RunStatus(row["status"])
            mode = RunMode(row["mode"])
            validate_transition(current, status, mode)
            if status is RunStatus.EXECUTING and mode is RunMode.SUPERVISED and not row["business_key_hash"]:
                raise ValueError("Execução supervisionada exige chave de idempotência reservada.")
            confirmed_stage = row["last_confirmed_stage"]
            if confirmed and stage is not None and status is not RunStatus.UNCERTAIN:
                confirmed_stage = stage
            connection.execute(
                """UPDATE runs SET status = ?, updated_at = ?, last_confirmed_stage = ?, error_category = ?
                   WHERE run_id = ?""",
                (
                    status.value,
                    now,
                    confirmed_stage,
                    category.value if category else None,
                    run_id,
                ),
            )
            connection.execute(
                """INSERT INTO run_events
                   (run_id, from_status, to_status, stage, confirmed, error_category, occurred_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    run_id,
                    current.value,
                    status.value,
                    stage,
                    1 if confirmed and status is not RunStatus.UNCERTAIN else 0,
                    category.value if category else None,
                    now,
                ),
            )

    def record_stage(self, run_id: str, stage: str) -> None:
        """Note an intention or a fact without changing the status of the run."""
        now = _now()
        with open_database(self.database_path) as connection:
            row = connection.execute("SELECT status FROM runs WHERE run_id = ?", (run_id,)).fetchone()
            if row is None:
                raise KeyError(f"Execução local não encontrada: {run_id}.")
            connection.execute("UPDATE runs SET updated_at = ? WHERE run_id = ?", (now, run_id))
            connection.execute(
                """INSERT INTO run_events
                   (run_id, from_status, to_status, stage, confirmed, error_category, occurred_at)
                   VALUES (?, ?, ?, ?, 0, NULL, ?)""",
                (run_id, row["status"], row["status"], stage, now),
            )

    def has_supervised_key(self, key_hash: str) -> bool:
        """Whether a real run already reserved this business key."""
        with open_database(self.database_path) as connection:
            row = connection.execute(
                "SELECT 1 FROM runs WHERE business_key_hash = ? AND mode = ?",
                (key_hash, RunMode.SUPERVISED.value),
            ).fetchone()
        return row is not None

    def add_document_reference(self, run_id: str, file_sha256: str, page_count: int) -> None:
        if len(file_sha256) != 64 or any(character not in "0123456789abcdef" for character in file_sha256):
            raise ValueError("file_sha256 precisa ser SHA-256 hexadecimal em minúsculas.")
        if page_count < 0:
            raise ValueError("page_count não pode ser negativo.")
        with open_database(self.database_path) as connection:
            connection.execute(
                "INSERT OR IGNORE INTO run_documents (run_id, file_sha256, page_count) VALUES (?, ?, ?)",
                (run_id, file_sha256, page_count),
            )

    def get(self, run_id: str) -> StoredRun | None:
        with open_database(self.database_path) as connection:
            row = connection.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
        return self._stored(row) if row else None

    def list_recent(self, limit: int = 50) -> list[StoredRun]:
        if limit < 1 or limit > 500:
            raise ValueError("limit deve estar entre 1 e 500.")
        with open_database(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM runs ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [self._stored(row) for row in rows]

    def list_recent_readonly(self, limit: int = 50) -> list[StoredRun]:
        if limit < 1 or limit > 500:
            raise ValueError("limit deve estar entre 1 e 500.")
        with open_database_readonly(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM runs ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [self._stored(row) for row in rows]

    @staticmethod
    def _stored(row: sqlite3.Row) -> StoredRun:
        return StoredRun(
            run_id=row["run_id"],
            mode=RunMode(row["mode"]),
            item_id=row["item_id"],
            status=RunStatus(row["status"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            last_confirmed_stage=row["last_confirmed_stage"],
            error_category=ErrorCategory(row["error_category"]) if row["error_category"] else None,
        )
