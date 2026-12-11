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
PAUSE_FLAG = "pausar.flag"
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


# -- persistent worker: commands from the panel and the worker's own state ----------------
COMMAND = "comando.json"
WORKER_STATE = "worker.json"


def post_command(folder: Path, command: dict) -> str:
    """Panel side: leave one command for the worker; returns its id."""
    folder.mkdir(parents=True, exist_ok=True)
    command_id = uuid.uuid4().hex[:12]
    _write_atomic(folder / COMMAND, {**command, "id": command_id})
    return command_id


def pending_command(folder: Path | None = None) -> dict | None:
    folder = folder or directory()
    if folder is None:
        return None
    try:
        data = json.loads((folder / COMMAND).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) and data.get("id") and data.get("tipo") else None


def wait_command(*, interruptible: bool = False) -> dict:
    """Worker side: block until the panel sends a command, consume it and return it.

    With `interruptible` a stop request ends the wait (StopRequested)."""
    folder = directory()
    if folder is None:
        raise MegaRpaError("O modo worker precisa do painel (MEGA_RPA_CONTROL_DIR).")
    folder.mkdir(parents=True, exist_ok=True)
    while True:
        if interruptible and (folder / STOP_FLAG).exists():
            raise StopRequested("Parada solicitada pelo painel.")
        command = pending_command(folder)
        if command is not None:
            (folder / COMMAND).unlink(missing_ok=True)
            runlog.event("comando:recebido", tipo=command["tipo"], id=command["id"])
            return command
        time.sleep(POLL_SECONDS)


def clear_stop() -> None:
    """After a job ended by Parar, the worker must accept the next job."""
    folder = directory()
    if folder is not None:
        (folder / STOP_FLAG).unlink(missing_ok=True)
        (folder / PAUSE_FLAG).unlink(missing_ok=True)


def pause_requested() -> bool:
    folder = directory()
    return folder is not None and (folder / PAUSE_FLAG).exists()


def clear_pause() -> None:
    folder = directory()
    if folder is not None:
        (folder / PAUSE_FLAG).unlink(missing_ok=True)


def set_worker_state(state: str, **fields) -> None:
    """Worker side: what the panel shows (autenticando, ocioso, executando, pausado...)."""
    folder = directory()
    if folder is None:
        return
    folder.mkdir(parents=True, exist_ok=True)
    _write_atomic(folder / WORKER_STATE, {"estado": state, "ts": time.time(), **fields})


def read_worker_state(folder: Path) -> dict | None:
    try:
        data = json.loads((folder / WORKER_STATE).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


SKIPPED = "puladas.json"


def read_skipped(folder: Path | None = None) -> list[dict]:
    """Measurements the robot left aside in this panel session, with the reason (newest last)."""
    folder = folder or directory()
    if folder is None:
        return []
    try:
        data = json.loads((folder / SKIPPED).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []


def _write_skipped(items: list[dict]) -> None:
    folder = directory()
    if folder is not None:
        folder.mkdir(parents=True, exist_ok=True)
        _write_atomic(folder / SKIPPED, items)


def record_skipped(
    medicao: str, contrato: str, nota: str, motivo: str, inicio: str, fim: str,
) -> None:
    """Remember one measurement left as exception so the panel can offer a retry."""
    items = [item for item in read_skipped() if item.get("medicao") != medicao]
    items.append({
        "medicao": medicao, "contrato": contrato, "nota": nota, "motivo": motivo,
        "inicio": inicio, "fim": fim, "ts": time.time(),
    })
    _write_skipped(items[-200:])


def forget_skipped(medicao: str | None = None) -> None:
    """Drop one measurement from the list (it is being retried) or, with None, all of them."""
    _write_skipped([] if medicao is None else [i for i in read_skipped() if i.get("medicao") != medicao])


def ask(
    prompt: str, options: tuple[tuple[str, str], ...] = (("", "Fechar"),), *, alert: bool = False,
    text: str | None = None, hint: bool = False,
) -> str:
    """Ask the operator. `options` are (value, label) pairs; returns the chosen value.

    A stop request answers by itself with the first option that is empty (close).
    With `text` the panel also shows a field with that label, and any typed text is the answer.
    With `hint` the terminal prompt lists the values to type.
    """
    folder = directory()
    if folder is None:
        shown = prompt
        if hint:
            shown += "\n" + "\n".join(f"  [{value or 'Enter'}] {label}" for value, label in options) + "\n> "
        try:
            return input(("\a" if alert else "") + shown)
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
            **({"campo": text} if text else {}),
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
