"""`lancar` in a persistent session: skip/back only before anything is written."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from mega_rpa.app import launch


class _Screen:
    stage = "documentos"
    page = None
    shots_dir = None

    def __init__(self):
        self.actions = SimpleNamespace(summary=lambda: "")

    def save_failure(self, label):
        pass


class _Report:
    path = "relatorio.csv"

    def __init__(self):
        self.rows = []

    def __call__(self, contrato, medicao, number, result, detail=""):
        self.rows.append((medicao, result))


def _entry(medicao):
    return SimpleNamespace(contrato="C", medicao=medicao, number="N" + medicao, fornecedor="F")


@pytest.fixture
def rig(monkeypatch, tmp_path):
    rig = SimpleNamespace(prompts=[], closed=[], processed=[], answers=[], fail_on={}, report=_Report())
    monkeypatch.setattr(launch, "_Recorder", lambda folder, screen: lambda name: None)
    monkeypatch.setattr(launch, "ActionLog", lambda path: SimpleNamespace(summary=lambda: ""))
    monkeypatch.setattr(launch.forms, "close_windows", lambda screen, discard: rig.closed.append(discard))
    monkeypatch.setattr(launch, "_choose", lambda *a, **k: [_entry("1"), _entry("2")])
    monkeypatch.setattr(launch, "_gate", lambda where: "")

    def process(screen, state, ledger, report, *, until, record):
        rig.processed.append(state.entry.medicao)
        failure = rig.fail_on.get(state.entry.medicao)
        if failure:
            rig.fail_on[state.entry.medicao] = None
            failure(state)
            raise launch.ScreenError("tela inesperada")
        state.finished = True

    def ask(prompt, options=(("", "Fechar"),), *, alert=False):
        rig.prompts.append((prompt, [value for value, _ in options]))
        return rig.answers.pop(0)

    monkeypatch.setattr(launch, "process", process)
    monkeypatch.setattr(launch, "_wait_enter", ask)
    monkeypatch.setattr(launch.screen_module, "RemoteScreen", lambda page: _Screen())
    monkeypatch.setattr(launch.importlib, "reload", lambda module: module)
    config = SimpleNamespace(data_dir=tmp_path)
    plan = launch.Plan(
        first=None, last=None, limit=None, wanted=None, until=None, session_folder=tmp_path,
        ledger=SimpleNamespace(transition=lambda *a, **k: None), report=rig.report,
    )
    rig.run = lambda: launch.execute(config, _Screen(), None, plan, worker=True)
    return rig


def test_skip_after_error_goes_to_next_measurement(rig):
    rig.fail_on["1"] = lambda state: None
    rig.answers = ["pular"]
    code, _ = rig.run()
    assert code == 0
    assert rig.processed == ["1", "2"]
    assert ("1", "pendente") in rig.report.rows
    assert rig.closed == [True]
    prompt, values = rig.prompts[0]
    assert "documentos" in prompt and "tela inesperada" in prompt
    assert values == ["r", "voltar", "pular", ""]


def test_back_restarts_same_measurement_from_first_step(rig):
    def failure(state):
        state.done.update({"medicoes", "documentos"})

    rig.fail_on["1"] = failure
    rig.answers = ["voltar"]
    seen = {}
    original = launch.process

    def spy(screen, state, *a, **k):
        seen.setdefault(state.entry.medicao, []).append(set(state.done))
        return original(screen, state, *a, **k)

    launch.process = spy  # restored by monkeypatch teardown order is not needed: same object name
    try:
        code, _ = rig.run()
    finally:
        launch.process = original
    assert code == 0
    assert seen["1"] == [set(), set()]  # second pass starts with nothing done


def test_after_a_write_only_resume_or_leave(rig):
    def failure(state):
        state.intended.add("anexos")
        state.run_id = "run-1"

    rig.fail_on["1"] = failure
    rig.answers = [""]
    code, _ = rig.run()
    assert code == 2
    assert rig.prompts[0][1] == ["r", ""]
    assert rig.closed == []
