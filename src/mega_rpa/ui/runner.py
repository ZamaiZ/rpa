"""Runs the robot as a subprocess, one at a time, and exposes what the panel needs to follow it."""

from __future__ import annotations

import json
import os
import re
import signal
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
SESSION = "sessao"  # the persistent worker: logs in once, then takes commands
JOBS = ("lancar", "follow-up")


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
    # worker only: the command being run now and the folder where the login was logged
    cmd_action: str | None = None
    cmd_args: list[str] = field(default_factory=list)
    cmd_started: float | None = None
    login_folder: Path | None = None
    login_offset: int = 0


def build_args(payload: dict) -> list[str]:
    """Translate a panel request into CLI arguments; refuses anything not in the allowed set."""
    action = payload.get("acao")
    if action == SESSION:
        return ["worker"]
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
        env["PYTHONUNBUFFERED"] = "1"  # the console must show each line as it is printed, not at exit
        env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(self.root / "src"), os.environ.get("PYTHONPATH", "")]))
        env.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(self.root / ".local" / "ms-playwright"))
        env[control.CONTROL_ENV] = str(self.control_dir)
        return env

    def start(self, payload: dict) -> dict:
        args = build_args(payload)
        with self._lock:
            if self.job is not None and self.job.process.poll() is None:
                raise RunnerError("Já existe uma execução em andamento.")
            self.control_dir.mkdir(parents=True, exist_ok=True)
            for name in (
                control.QUESTION, control.ANSWER, control.STOP_FLAG, control.PAUSE_FLAG, control.COMMAND,
                control.WORKER_STATE,
            ):
                (self.control_dir / name).unlink(missing_ok=True)
            command = [sys.executable, "-u", "-X", "utf8", "-m", "mega_rpa"]
            if self.config_path is not None:
                command += ["--config", str(self.config_path)]
            command += args
            # Windows: own process group. POSIX: own session, so kill() can end Chromium with it.
            group = (
                {"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)}
                if os.name == "nt"
                else {"start_new_session": True}
            )
            process = subprocess.Popen(
                command,
                cwd=self.root,
                env=self._environment(),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                **group,
            )
            job = Job(action=args[0], args=args, started=time.time(), process=process)
            self.job = job
            threading.Thread(target=self._pump, args=(job,), daemon=True).start()
            return self.snapshot()

    # -- persistent session (worker) ------------------------------------
    def _worker(self) -> Job:
        job = self.job
        if job is None or job.process.poll() is not None or job.action != "worker":
            raise RunnerError("Não há sessão do robô aberta. Conecte primeiro.")
        return job

    def send(self, payload: dict) -> dict:
        """Send one command to the open session: rodar, recarregar or encerrar."""
        kind = payload.get("tipo")
        with self._lock:
            job = self._worker()
            state = control.read_worker_state(self.control_dir) or {}
            if control.pending_command(self.control_dir) is not None:
                raise RunnerError("O comando anterior ainda não foi recebido pela sessão.")
            if kind == "rodar":
                if state.get("estado") != "ocioso":
                    raise RunnerError("A sessão está ocupada; espere terminar, pare ou responda a pergunta.")
                args = build_args(payload)
                if args[0] not in JOBS:
                    raise RunnerError("A sessão só executa lançar e follow-up.")
                command = {"tipo": "rodar", "args": args}
                job.cmd_action, job.cmd_args = args[0], args
                job.cmd_started, job.session_id, job.events_offset = time.time(), None, 0
            elif kind in ("mudar_periodo", "cancelar_periodo"):
                if state.get("estado") != "aguardando_periodo":
                    raise RunnerError("O robô não está esperando um novo período.")
                command = {"tipo": kind}
                if kind == "mudar_periodo":
                    first, last = payload.get("inicio"), payload.get("fim")
                    if not (DATE_FORMAT.match(str(first)) and DATE_FORMAT.match(str(last))):
                        raise RunnerError("Use datas no formato DD/MM/AAAA.")
                    command.update(inicio=str(first), fim=str(last))
            elif kind in ("recarregar", "encerrar"):
                if kind == "recarregar" and state.get("estado") != "ocioso":
                    raise RunnerError("Só dá para recarregar o código com a sessão ociosa.")
                command = {"tipo": kind}
            else:
                raise RunnerError("Comando desconhecido.")
            control.post_command(self.control_dir, command)
            return self.snapshot()

    def _pump(self, job: Job) -> None:
        assert job.process.stdout is not None
        for raw in iter(job.process.stdout.readline, b""):
            text = raw.decode("utf-8", errors="replace").rstrip("\r\n").replace("\a", "")
            with self._lock:
                job.seq += 1
                job.console.append({"n": job.seq, "t": round(time.time() - job.started, 2), "texto": text})
            try:  # echo to the terminal that runs the panel
                print(f"[robô] {text}", flush=True)
            except (OSError, UnicodeError):
                pass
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
        if value not in allowed and not (question.get("campo") and len(value) <= 200):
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

    def pause(self) -> None:
        """Ask the worker to stop between two measurements and wait for the operator."""
        with self._lock:
            job = self.job
            if job is None or job.process.poll() is not None or job.action != "worker":
                raise RunnerError("Só dá pausar com uma sessão do robô executando.")
            self.control_dir.mkdir(parents=True, exist_ok=True)
            (self.control_dir / control.PAUSE_FLAG).write_text("1", encoding="utf-8")

    def kill(self) -> None:
        """Last resort: ends the robot and its Chromium without letting it record anything."""
        with self._lock:
            job = self.job
            if job is None or job.process.poll() is not None:
                raise RunnerError("Nenhuma execução em andamento.")
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/PID", str(job.process.pid), "/T", "/F"],
                    capture_output=True, check=False,
                )
            else:
                try:
                    os.killpg(os.getpgid(job.process.pid), signal.SIGKILL)
                except ProcessLookupError:
                    pass

    # -- reading -------------------------------------------------------
    def question(self) -> dict | None:
        path = self.control_dir / control.QUESTION
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        return data if isinstance(data, dict) and "options" in data else None

    def _current(self, job: Job) -> str:
        """The command whose session folder we follow: the worker's job or the process itself."""
        return (job.cmd_action or "") if job.action == "worker" else job.action

    def _discover_session(self, job: Job) -> None:
        action = self._current(job)
        if job.session_id or action not in runs.COMMANDS:
            return
        base = self.data_dir / action
        if not base.is_dir():
            return
        threshold = datetime.fromtimestamp((job.cmd_started or job.started) - 2).strftime("%Y%m%d-%H%M%S")
        candidates = sorted(
            item.name for item in base.iterdir()
            if item.name >= threshold and (item / "run.jsonl").is_file()
        )
        if candidates:
            job.session_id = candidates[0]

    @staticmethod
    def _scan(job: Job, events: list[dict]) -> None:
        for event in events:
            kind = event.get("tipo")
            if kind == "captcha:aguardando":
                job.captcha = True
            elif kind in {"login:megaerp_clicado", "login:portal_timeout", "login:falhou"}:
                job.captcha = False

    def _track_events(self, job: Job) -> None:
        if job.action == "worker":
            if job.login_folder is None:
                state = control.read_worker_state(self.control_dir) or {}
                if state.get("pasta_login"):
                    job.login_folder = Path(state["pasta_login"])
            if job.login_folder is not None:
                events, job.login_offset = runs.read_events(job.login_folder, job.login_offset)
                self._scan(job, events)
        if not job.session_id:
            return
        folder = self.data_dir / self._current(job) / job.session_id
        events, job.events_offset = runs.read_events(folder, job.events_offset)
        self._scan(job, events)

    def snapshot(self, console_after: int = 0) -> dict:
        with self._lock:
            job = self.job
            if job is None:
                return {"estado": "ocioso", "acao": None}
            self._discover_session(job)
            self._track_events(job)
            alive = job.process.poll() is None
            question = self.question() if alive else None
            worker = control.read_worker_state(self.control_dir) if alive and job.action == "worker" else None
            if worker and worker.get("estado") == "ocioso" and control.pending_command(self.control_dir) is None:
                job.stop_requested = None  # the worker finished (or never started) the stopped job
            if not alive:
                state = "concluido" if job.exit_code == 0 else "encerrado"
            elif job.stop_requested:
                state = "parando"
            elif question:
                state = "aguardando_voce"
            elif job.captcha:
                state = "captcha"
            elif worker and worker.get("estado") == "ocioso" and control.pending_command(self.control_dir) is None:
                state = "sessao_pronta"
            elif worker and worker.get("estado") == "aguardando_periodo":
                state = "aguardando_periodo"
            elif worker and worker.get("estado") == "autenticando":
                state = "autenticando"
            else:
                state = "executando"
            return {
                "estado": state,
                "modo": "sessao" if job.action == "worker" else "execucao",
                "acao": self._current(job) or job.action,
                "argumentos": job.cmd_args if job.action == "worker" else job.args,
                "inicio": job.cmd_started or job.started,
                "fim": job.finished,
                "codigo_saida": job.exit_code,
                "ultimo_codigo": (worker or {}).get("ultimo_codigo"),
                "periodo": (
                    {"inicio": worker.get("inicio"), "fim": worker.get("fim")}
                    if worker and worker.get("estado") == "aguardando_periodo" else None
                ),
                "sessao": job.session_id,
                "pergunta": question,
                "puladas": control.read_skipped(self.control_dir),
                "parada_pedida_em": job.stop_requested,
                "console": [line for line in job.console if line["n"] > console_after],
                "console_ultimo": job.seq,
            }

    def active_session(self) -> tuple[str, str] | None:
        job = self.job
        if job and job.session_id and job.process.poll() is None:
            return self._current(job), job.session_id
        return None

    def shutdown(self) -> None:
        job = self.job
        if job and job.process.poll() is None:
            self.kill()
