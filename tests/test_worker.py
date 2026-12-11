"""Persistent worker: command channel, panel-side validation and the job loop (no browser)."""

from __future__ import annotations

import threading

import pytest

from mega_rpa.app import control, worker
from mega_rpa.ui.runner import Runner, RunnerError, build_args


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setenv(control.CONTROL_ENV, str(tmp_path))
    return tmp_path


def test_command_roundtrip(folder):
    command_id = control.post_command(folder, {"tipo": "rodar", "args": ["follow-up"]})
    assert control.pending_command(folder)["id"] == command_id
    received = control.wait_command()
    assert received["tipo"] == "rodar" and received["args"] == ["follow-up"]
    assert control.pending_command(folder) is None


def test_worker_state_roundtrip(folder):
    control.set_worker_state("ocioso", ultimo_codigo=0)
    assert control.read_worker_state(folder)["estado"] == "ocioso"


def test_build_args_session_starts_the_worker():
    assert build_args({"acao": "sessao"}) == ["worker"]


def test_send_needs_an_open_session(tmp_path):
    runner = Runner(tmp_path, tmp_path)
    with pytest.raises(RunnerError):
        runner.send({"tipo": "rodar", "acao": "follow-up"})


class _Session:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_worker_logs_in_once_and_runs_many_jobs(folder, monkeypatch, tmp_path):
    logins, jobs = [], []
    monkeypatch.setattr(worker, "BrowserSession", lambda **kw: _Session())
    monkeypatch.setattr(worker, "DownloadCollector", lambda session: object())
    monkeypatch.setattr(worker, "load_credentials", lambda path: type("C", (), {"portal": 1, "app": 2})())
    monkeypatch.setattr(worker, "portal_login", lambda *a: logins.append("portal") or type("S", (), {"page": None, "wait_stable": lambda self: None})())
    monkeypatch.setattr(worker, "launch_mega", lambda screen: None)
    monkeypatch.setattr(worker, "mega_login", lambda *a: None)

    def fake_job(config, screen, downloads, args):
        jobs.append(args)
        return (2 if len(jobs) == 1 else 0), screen

    monkeypatch.setattr(worker, "_run_job", fake_job)
    config = type("Cfg", (), {"env_file": None, "orion_url": "", "data_dir": tmp_path / "data"})()

    result = {}
    thread = threading.Thread(target=lambda: result.update(code=worker.run_worker(config)))
    thread.start()

    def wait_state(name):
        for _ in range(100):
            state = control.read_worker_state(folder)
            if state and state["estado"] == name and control.pending_command(folder) is None:
                return state
            threading.Event().wait(0.1)
        raise AssertionError(f"worker never reached {name}")

    wait_state("ocioso")
    control.post_command(folder, {"tipo": "rodar", "args": ["follow-up", "--inicio", "01/01/2026", "--fim", "02/01/2026"]})
    assert wait_state("ocioso")  # failed job: back to idle, same session
    for _ in range(50):
        if jobs:
            break
        threading.Event().wait(0.1)
    control.post_command(folder, {"tipo": "rodar", "args": ["follow-up"]})
    for _ in range(100):
        if len(jobs) == 2:
            break
        threading.Event().wait(0.1)
    wait_state("ocioso")
    control.post_command(folder, {"tipo": "encerrar"})
    thread.join(10)
    assert result["code"] == 0
    assert logins == ["portal"]  # one login for two jobs
    assert len(jobs) == 2


def test_runner_accepts_period_only_when_the_worker_waits_for_it(tmp_path):
    import subprocess
    import sys

    runner = Runner(tmp_path, tmp_path)
    runner.control_dir.mkdir(parents=True)
    process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        from mega_rpa.ui.runner import Job
        import time as _time

        runner.job = Job(action="worker", args=["worker"], started=_time.time(), process=process)
        (runner.control_dir / control.WORKER_STATE).write_text('{"estado": "ocioso"}', encoding="utf-8")
        with pytest.raises(RunnerError):
            runner.send({"tipo": "mudar_periodo", "inicio": "01/02/2026", "fim": "07/02/2026"})
        (runner.control_dir / control.WORKER_STATE).write_text('{"estado": "aguardando_periodo"}', encoding="utf-8")
        with pytest.raises(RunnerError):
            runner.send({"tipo": "mudar_periodo", "inicio": "2026-02-01", "fim": "07/02/2026"})
        runner.send({"tipo": "mudar_periodo", "inicio": "01/02/2026", "fim": "07/02/2026"})
        assert control.pending_command(runner.control_dir)["inicio"] == "01/02/2026"
    finally:
        process.kill()
