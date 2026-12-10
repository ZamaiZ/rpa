"""Runs the robot as a subprocess, one at a time, and exposes what the panel needs to follow it."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from ..app import control
from . import runs

DATE_FORMAT = re.compile(r"^\d{2}/\d{2}/\d{4}$")
SCENARIOS = ("success", "timeout", "session-expired", "unexpected-response", "uncertain")
ACTIONS = ("lancar", "follow-up", "analisar", "simulate")


class RunnerError(Exception):
    """The request cannot start a run (busy, invalid arguments)."""


@dataclass
class Job:
    action: str
    args: list[str]
    started: float
    process: subprocess.Popen
    session_id: str | None = None
    stop_requested: float | None = None
    exit_code: int | None = None
    finished: float | None = None
    console: deque = field(default_factory=lambda: deque(maxlen=4000))
    seq: int = 0
    captcha: bool = False
    events_offset: int = 0


def build_args(payload: dict) -> list[str]:
    """Translate a panel request into CLI arguments; refuses anything not in the allowed set."""
    action = payload.get("acao")
    if action not in ACTIONS:
        raise RunnerError("Ação desconhecida.")
    args = [action]
    if action == "simulate":
        scenario = payload.get("cenario", "success")
        if scenario not in SCENARIOS:
            raise RunnerError("Cenário desconhecido.")
        return [action, "--scenario", scenario]
    if action == "analisar":
        folder = payload.get("pasta")
        return [action, str(folder)] if folder else [action]
    first, last = payload.get("inicio"), payload.get("fim")
    if bool(first) != bool(last):
        raise RunnerError("Informe início e fim juntos.")
    if first:
        if not (DATE_FORMAT.match(str(first)) and DATE_FORMAT.match(str(last))):
            raise RunnerError("Use datas no formato DD/MM/AAAA.")
        args += ["--inicio", str(first), "--fim", str(last)]
    limit = payload.get("limite")
    has_limit = limit not in (None, "")
    if action == "follow-up":
        if has_limit:
            args += ["--limite", str(_positive(limit))]
        return args
    if payload.get("todas"):
        args.append("--todas")
    elif has_limit:
        args += ["--limite", str(_positive(limit))]
    if payload.get("medicao"):
        medicao = str(payload["medicao"]).strip()
        if not re.fullmatch(r"[\w./-]{1,40}", medicao):
            raise RunnerError("Número de medição inválido.")
        args += ["--medicao", medicao]
    if payload.get("ensaio"):
        if payload.get("todas") or (_positive(limit) if has_limit else 1) != 1:
            raise RunnerError("O ensaio usa uma única medição.")
        args += ["--ate", "itens"]
    return args


def _positive(value) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise RunnerError("O limite precisa ser um número inteiro.") from None
    if number < 1:
        raise RunnerError("O limite precisa ser positivo.")
    return number


class Runner:
    def __init__(self, root: Path, data_dir: Path, config_path: Path | None = None) -> None:
        self.root = root
        self.data_dir = data_dir
        self.config_path = config_path
        self.control_dir = data_dir / "ui" / "control"
        self.job: Job | None = None
        self._lock = threading.RLock()

    # -- lifecycle -----------------------------------------------------
    def _environment(self) -> dict[str, str]:
        env = dict(os.environ)
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONPATH"] = str(self.root / "src")
        env.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(self.root / ".local" / "ms-playwright"))
        env[control.CONTROL_ENV] = str(self.control_dir)
        return env

    def start(self, payload: dict) -> dict:
        args = build_args(payload)
        with self._lock:
            if self.job is not None and self.job.process.poll() is None:
                raise RunnerError("Já existe uma execução em andamento.")
            self.control_dir.mkdir(parents=True, exist_ok=True)
            for name in (control.QUESTION, control.ANSWER, control.STOP_FLAG):
                (self.control_dir / name).unlink(missing_ok=True)
            command = [sys.executable, "-X", "utf8", "-m", "mega_rpa"]
            if self.config_path is not None:
                command += ["--config", str(self.config_path)]
            command += args
            flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            process = subprocess.Popen(
                command,
                cwd=self.root,
                env=self._environment(),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                creationflags=flags,
            )
            job = Job(action=args[0], args=args, started=time.time(), process=process)
            self.job = job
            threading.Thread(target=self._pump, args=(job,), daemon=True).start()
            return self.snapshot()

    def _pump(self, job: Job) -> None:
        assert job.process.stdout is not None
        for raw in iter(job.process.stdout.readline, b""):
            text = raw.decode("utf-8", errors="replace").rstrip("\r\n").replace("\a", "")
            with self._lock:
                job.seq += 1
                job.console.append({"n": job.seq, "t": round(time.time() - job.started, 2), "texto": text})
        job.process.wait()
        with self._lock:
            job.exit_code = job.process.returncode
            job.finished = time.time()
            job.captcha = False

    # -- control -------------------------------------------------------
    def answer(self, value: str) -> None:
        question = self.question()
        if question is None:
            raise RunnerError("Nenhuma pergunta aberta.")
        allowed = {option["value"] for option in question["options"]}
        if value not in allowed:
            raise RunnerError("Resposta não permitida.")
        payload = {"id": question["id"], "resposta": value}
        temporary = self.control_dir / "resposta.json.tmp"
        temporary.write_text(json.dumps(payload), encoding="utf-8")
        os.replace(temporary, self.control_dir / control.ANSWER)

    def stop(self) -> None:
        with self._lock:
            job = self.job
            if job is None or job.process.poll() is not None:
                raise RunnerError("Nenhuma execução em andamento.")
            self.control_dir.mkdir(parents=True, exist_ok=True)
            (self.control_dir / control.STOP_FLAG).write_text("1", encoding="utf-8")
            job.stop_requested = job.stop_requested or time.time()

    def kill(self) -> None:
        """Last resort: ends the robot and its Chromium without letting it record anything."""
        with self._lock:
            job = self.job
            if job is None or job.process.poll() is not None:
                raise RunnerError("Nenhuma execução em andamento.")
            subprocess.run(
                ["taskkill", "/PID", str(job.process.pid), "/T", "/F"],
                capture_output=True, check=False,
            )

    # -- reading -------------------------------------------------------
    def question(self) -> dict | None:
        path = self.control_dir / control.QUESTION
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        return data if isinstance(data, dict) and "options" in data else None

    def _discover_session(self, job: Job) -> None:
        if job.session_id or job.action not in runs.COMMANDS:
            return
        base = self.data_dir / job.action
        if not base.is_dir():
            return
        threshold = datetime.fromtimestamp(job.started - 2).strftime("%Y%m%d-%H%M%S")
        candidates = sorted(
            item.name for item in base.iterdir()
            if item.name >= threshold and (item / "run.jsonl").is_file()
        )
        if candidates:
            job.session_id = candidates[0]

    def _track_events(self, job: Job) -> None:
        if not job.session_id:
            return
        folder = self.data_dir / job.action / job.session_id
        events, job.events_offset = runs.read_events(folder, job.events_offset)
        for event in events:
            kind = event.get("tipo")
            if kind == "captcha:aguardando":
                job.captcha = True
            elif kind in {"login:megaerp_clicado", "login:portal_timeout", "login:falhou"}:
                job.captcha = False

    def snapshot(self, console_after: int = 0) -> dict:
        with self._lock:
            job = self.job
            if job is None:
                return {"estado": "ocioso", "acao": None}
            self._discover_session(job)
            self._track_events(job)
            alive = job.process.poll() is None
            question = self.question() if alive else None
            if not alive:
                state = "concluido" if job.exit_code == 0 else "encerrado"
            elif job.stop_requested:
                state = "parando"
            elif question:
                state = "aguardando_voce"
            elif job.captcha:
                state = "captcha"
            else:
                state = "executando"
            return {
                "estado": state,
                "acao": job.action,
                "argumentos": job.args,
                "inicio": job.started,
                "fim": job.finished,
                "codigo_saida": job.exit_code,
                "sessao": job.session_id,
                "pergunta": question,
                "parada_pedida_em": job.stop_requested,
                "console": [line for line in job.console if line["n"] > console_after],
                "console_ultimo": job.seq,
            }

    def active_session(self) -> tuple[str, str] | None:
        job = self.job
        if job and job.session_id and job.process.poll() is None:
            return job.action, job.session_id
        return None

    def shutdown(self) -> None:
        job = self.job
        if job and job.process.poll() is None:
            self.kill()
