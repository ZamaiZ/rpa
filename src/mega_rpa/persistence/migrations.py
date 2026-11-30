"""Small, ordered SQLite migrations tracked with PRAGMA user_version."""

from __future__ import annotations

import sqlite3


CURRENT_SCHEMA_VERSION = 2


def apply_migrations(connection: sqlite3.Connection) -> None:
    current = int(connection.execute("PRAGMA user_version").fetchone()[0])
    if current > CURRENT_SCHEMA_VERSION:
        raise RuntimeError(
            f"Banco em versão {current}; esta ferramenta suporta até {CURRENT_SCHEMA_VERSION}."
        )
    if current < 1:
        with connection:
            connection.executescript(
                """
                BEGIN IMMEDIATE;
                CREATE TABLE runs (
                    run_id TEXT PRIMARY KEY,
                    mode TEXT NOT NULL,
                    item_id TEXT NOT NULL,
                    business_key_hash TEXT,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    last_confirmed_stage TEXT,
                    error_category TEXT
                );

                CREATE UNIQUE INDEX unique_supervised_business_key
                ON runs (business_key_hash)
                WHERE mode = 'supervised' AND business_key_hash IS NOT NULL;

                CREATE TABLE run_events (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
                    from_status TEXT,
                    to_status TEXT NOT NULL,
                    stage TEXT,
                    confirmed INTEGER NOT NULL DEFAULT 0,
                    error_category TEXT,
                    occurred_at TEXT NOT NULL
                );

                PRAGMA user_version = 1;
                COMMIT;
                """
            )
        current = 1
    if current < 2:
        with connection:
            connection.executescript(
                """
                BEGIN IMMEDIATE;
                CREATE TABLE run_documents (
                    run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
                    file_sha256 TEXT NOT NULL,
                    page_count INTEGER NOT NULL CHECK (page_count >= 0),
                    PRIMARY KEY (run_id, file_sha256)
                );
                PRAGMA user_version = 2;
                COMMIT;
                """
            )
