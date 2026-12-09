"""Complete run log: every action, wait, reading, retry and error, with timestamps.

One process-wide log. `start(folder)` opens `run.log` (readable) and `run.jsonl`
(structured) and survives module reloads of the adapters and "retomar" turns.
Before `start`, events are kept in memory and flushed when it is called.
Secrets are never written: callers pass them as `secret=True` or under a
sensitive key, and both become `***`.
"""

from __future__ import annotations

import json
import threading
import time
import traceback
from collections import defaultdict
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

_SENSITIVE = ("senha", "password", "token", "secret", "segredo", "pass")
_MAX_TEXT = 400

_lock = threading.RLock()
_folder: Path | None = None
_text = None
_jsonl = None
_t0 = time.monotonic()
_last = _t0
_context: dict = {}
_pending: list[tuple[str, dict, str]] = []
_totals: dict[str, float] = defaultdict(float)
_counts: dict[str, int] = defaultdict(int)
_echo = True
_issues: dict[str, int] = defaultdict(int)  # "NIVEL kind (etapa)" -> how many times
_slow: list[tuple[float, str]] = []  # (seconds, what) of the longest gaps between events
_SLOW_MIN = 2.0


def _clip(value):
    if isinstance(value, str) and len(value) > _MAX_TEXT:
        return value[:_MAX_TEXT] + f"…(+{len(value) - _MAX_TEXT})"
    if isinstance(value, (list, tuple)):
        return [_clip(item) for item in value]
    if isinstance(value, dict):
        return {key: _clip(item) for key, item in value.items()}
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return value if isinstance(value, str) else repr(value)


def _clean(fields: dict) -> dict:
    out = {}
    for key, value in fields.items():
        out[key] = "***" if any(word in key.lower() for word in _SENSITIVE) else _clip(value)
    return out


def folder() -> Path | None:
    return _folder


def start(folder_path: Path, *, echo: bool = True) -> None:
    """Open the log files in `folder_path`; calling again on the same folder only marks a resume."""
    global _folder, _text, _jsonl, _echo
    with _lock:
        _echo = echo
        folder_path = Path(folder_path)
        folder_path.mkdir(parents=True, exist_ok=True)
        resumed = _folder == folder_path
        if not resumed:
            close()
            _folder = folder_path
            _text = (folder_path / "run.log").open("a", encoding="utf-8", buffering=1)
            _jsonl = (folder_path / "run.jsonl").open("a", encoding="utf-8", buffering=1)
        queued, _pending[:] = list(_pending), []
        for kind, fields, level in queued:
            _write(kind, fields, console=False, level=level)
        if resumed:
            event("RETOMADA", console=False)


def close() -> None:
    global _text, _jsonl, _folder
    with _lock:
        for handle in (_text, _jsonl):
            if handle is not None:
                try:
                    handle.close()
                except OSError:
                    pass
        _text = _jsonl = None
        _folder = None


def set_context(**fields) -> None:
    """Fields (etapa, tentativa, medicao...) added to every following event; None removes one."""
    with _lock:
        for key, value in fields.items():
            if value is None:
                _context.pop(key, None)
            else:
                _context[key] = value


def _write(kind: str, fields: dict, *, console: bool, level: str = "INFO") -> None:
    global _last
    now = time.monotonic()
    stamp = datetime.now()
    delta = now - _last
    _last = now
    if level in ("WARN", "ERRO"):
        _issues[f"{level} {kind} [{_context.get('etapa', '-')}]"] += 1
    if delta >= _SLOW_MIN:
        _slow.append((delta, f"{kind} [{_context.get('etapa', '-')}]"))
        _slow.sort(reverse=True)
        del _slow[10:]
    record = {
        "ts": stamp.isoformat(timespec="milliseconds"),
        "t": round(now - _t0, 3),
        "delta": round(delta, 3),
        "nivel": level,
        "tipo": kind,
        **_context,
        **fields,
    }
    where = f"[{_context['etapa']}] " if "etapa" in _context else ""
    attempt = f"(t{_context['tentativa']}) " if "tentativa" in _context else ""
    details = " ".join(f"{key}={value!r}" if isinstance(value, str) else f"{key}={value}"
                       for key, value in fields.items())
    line = f"{stamp:%H:%M:%S.%f}"[:-3] + f" +{delta:7.3f}s {level:<5} {where}{attempt}{kind}" + (f" | {details}" if details else "")
    if _text is not None:
        _text.write(line + "\n")
        _jsonl.write(json.dumps(record, ensure_ascii=False) + "\n")
    if console and _echo and level in ("WARN", "ERRO"):
        print(line)


def event(kind: str, *, level: str = "INFO", console: bool = True, **fields) -> None:
    """Log one event. WARN/ERRO also print to the console."""
    fields = _clean(fields)
    with _lock:
        if _text is None:
            _pending.append((kind, fields, level))
            return
        _write(kind, fields, console=console, level=level)


def warn(kind: str, **fields) -> None:
    event(kind, level="WARN", **fields)


def error(kind: str, exc: BaseException | None = None, **fields) -> None:
    if exc is not None:
        fields["erro"] = f"{type(exc).__name__}: {exc}"
        fields["traceback"] = "".join(traceback.format_exception(exc)).strip()
    event(kind, level="ERRO", **fields)


def say(message: str, **fields) -> None:
    """A console message that is also logged. Use in place of print()."""
    event("mensagem", console=False, texto=message, **fields)
    print(message)


def account(category: str, seconds: float) -> None:
    """Add time to a category for the final summary (acao, espera, ocr, retry...)."""
    with _lock:
        _totals[category] += seconds
        _counts[category] += 1


@contextmanager
def span(kind: str, *, category: str | None = None, **fields):
    """Log start and end of a block with its duration and result; an exception is logged and re-raised."""
    started = time.monotonic()
    event(f"{kind}:inicio", **fields)
    try:
        yield
    except BaseException as exc:
        elapsed = time.monotonic() - started
        if category:
            account(category, elapsed)
        error(f"{kind}:falhou", exc, duracao_s=round(elapsed, 3), **fields)
        raise
    elapsed = time.monotonic() - started
    if category:
        account(category, elapsed)
    event(f"{kind}:fim", duracao_s=round(elapsed, 3), **fields)


def summary() -> str:
    with _lock:
        if not _totals:
            return "Sem tempos registrados."
        rows = [f"{name}: {_counts[name]}x, {seconds:.1f}s" for name, seconds in sorted(_totals.items())]
        return "Tempo por categoria — " + "; ".join(rows) + f". Total decorrido {time.monotonic() - _t0:.1f}s."


def problems() -> str:
    """Warnings, errors and the longest silent gaps, so misclicks and stalls stand out."""
    with _lock:
        parts = [f"{count}x {name}" for name, count in sorted(_issues.items(), key=lambda i: -i[1])]
        slow = [f"{seconds:.1f}s {what}" for seconds, what in _slow]
    text = "Avisos/erros: " + ("; ".join(parts) if parts else "nenhum")
    return text + ". Maiores intervalos entre eventos: " + ("; ".join(slow) if slow else "nenhum") + "."


def finish() -> None:
    event("RESUMO", console=False, texto=summary())
    event("RESUMO:problemas", console=False, texto=problems())
