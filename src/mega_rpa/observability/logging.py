"""Structured JSON logging with conservative field masking."""

from __future__ import annotations

import json
import logging
import re
from datetime import UTC, datetime
from typing import TextIO


_SENSITIVE_PARTS = (
    "password",
    "passwd",
    "token",
    "cookie",
    "secret",
    "credential",
    "authorization",
    "session",
    "documenttext",
    "pdftext",
    "rawvalue",
)
_SAFE_EXTRA_FIELDS = {
    "run_id",
    "item_id",
    "mode",
    "status",
    "stage",
    "error_category",
    "duration_ms",
}
_INLINE_AUTHORIZATION = re.compile(r"(?i)\b(authorization\s*[:=]\s*)(bearer\s+|basic\s+)?[^\s,;]+")
_INLINE_SECRET = re.compile(r"(?i)\b(password|token|cookie|secret)\s*[:=]\s*[^\s,;]+")


def mask_sensitive(value: object, key: str | None = None) -> object:
    """Mask nested values under common secret and document-content keys."""
    normalized = re.sub(r"[^a-z]", "", (key or "").lower())
    if key is not None and any(part in normalized for part in _SENSITIVE_PARTS):
        return "[REDACTED]"
    if isinstance(value, dict):
        return {str(k): mask_sensitive(v, str(k)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [mask_sensitive(item) for item in value]
    if isinstance(value, str):
        value = _INLINE_AUTHORIZATION.sub(r"\1\2[REDACTED]", value)
        return _INLINE_SECRET.sub(r"\1=[REDACTED]", value)
    return value


class JsonLineFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        message = mask_sensitive(record.getMessage())
        payload: dict[str, object] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": message,
        }
        for name in _SAFE_EXTRA_FIELDS:
            if hasattr(record, name):
                payload[name] = mask_sensitive(getattr(record, name), name)
        if record.exc_info:
            payload["exception_type"] = record.exc_info[0].__name__ if record.exc_info[0] else "Exception"
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def configure_logging(level: str = "INFO", stream: TextIO | None = None) -> None:
    resolved_level = getattr(logging, level.upper(), None)
    if not isinstance(resolved_level, int):
        raise ValueError("Nível de log inválido.")
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonLineFormatter())
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(resolved_level)
