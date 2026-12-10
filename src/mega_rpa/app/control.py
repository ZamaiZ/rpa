"""Control channel between the robot and the web panel.

Without `MEGA_RPA_CONTROL_DIR` nothing changes: questions go to the terminal with
`input()`. With it, the robot writes `pergunta.json` in that folder and waits for the
panel to write `resposta.json`; the panel stops the run by creating `parar.flag`.
"""

from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path

from ..errors import MegaRpaError
from ..observability import runlog

CONTROL_ENV = "MEGA_RPA_CONTROL_DIR"
QUESTION = "pergunta.json"
ANSWER = "resposta.json"
STOP_FLAG = "parar.flag"
POLL_SECONDS = 0.3


class StopRequested(MegaRpaError):
    """The operator pressed Parar in the panel; stop at the next safe point."""

    category = "stop"


def directory() -> Path | None:
    raw = os.environ.get(CONTROL_ENV)
    return Path(raw) if raw else None


def stop_requested() -> bool:
    folder = directory()
    return folder is not None and (folder / STOP_FLAG).exists()


def raise_if_stopped() -> None:
    if stop_requested():
        runlog.event("parada:solicitada")
        raise StopRequested("Parada solicitada pelo painel.")


def _write_atomic(path: Path, payload: dict) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, path)


def ask(prompt: str, options: tuple[tuple[str, str], ...] = (("", "Fechar"),), *, alert: bool = False) -> str:
    """Ask the operator. `options` are (value, label) pairs; returns the chosen value.

    A stop request answers by itself with the first option that is empty (close).
    """
    folder = directory()
    if folder is None:
        try:
            return input(("\a" if alert else "") + prompt)
        except (EOFError, KeyboardInterrupt):
            return ""
    folder.mkdir(parents=True, exist_ok=True)
    answer_path = folder / ANSWER
    answer_path.unlink(missing_ok=True)
    question_id = uuid.uuid4().hex[:12]
    _write_atomic(
        folder / QUESTION,
        {
            "id": question_id,
            "prompt": prompt.strip(),
            "alert": alert,
            "options": [{"value": value, "label": label} for value, label in options],
        },
    )
    runlog.event("pergunta:aberta", pergunta=prompt.strip(), id=question_id)
    print(f"[painel] aguardando resposta: {prompt.strip()}")
    try:
        while True:
            if (folder / STOP_FLAG).exists():
                return ""
            try:
                data = json.loads(answer_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                data = None
            if isinstance(data, dict) and data.get("id") == question_id:
                return str(data.get("resposta", ""))
            time.sleep(POLL_SECONDS)
    finally:
        (folder / QUESTION).unlink(missing_ok=True)
        answer_path.unlink(missing_ok=True)
