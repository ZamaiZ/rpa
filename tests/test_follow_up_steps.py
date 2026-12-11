"""Follow-Up as steps: retry, skip and go back without a browser (screen helpers replaced)."""

from __future__ import annotations

from datetime import date

import pytest

from mega_rpa.adapters.mega import follow_up as fu
from mega_rpa.errors import ScreenError


class _Screen:
    def capture(self):
        return None

    def wait_stable(self, **kw):
        return None

    def save_failure(self, label):
        pass


@pytest.fixture
def world(monkeypatch, tmp_path):
    state = {"row": 0, "rows": ["1", "2", "3"], "fail": {}, "prepared": 0, "exported": []}

    def read_row(image, grid, y):
        return fu.Measurement("C", state["rows"][state["row"]], "F", "01/01/2026", "1,00")

    def export(screen, downloads, measurement, folder, step, sufficient):
        if state["fail"].get(measurement.medicao, 0) > 0:
            state["fail"][measurement.medicao] -= 1
            raise ScreenError("janela não abriu")
        measurement.situacao = "baixado"
        state["exported"].append(measurement.medicao)

    def next_row(screen, grid):
        if state["row"] + 1 >= len(state["rows"]):
            return False
        state["row"] += 1
        return True

    def prepare_open(screen):
        state["prepared"] += 1
        state["row"] = 0

    monkeypatch.setattr(fu, "_close_leftovers", lambda s: None)
    monkeypatch.setattr(fu, "_open_module", prepare_open)
    monkeypatch.setattr(fu, "_apply_filters", lambda *a: None)
    monkeypatch.setattr(fu, "_read_grid", lambda s: object())
    monkeypatch.setattr(fu, "_show_invoices_tab", lambda s: None)
    monkeypatch.setattr(fu, "_grid_bounds", lambda image, grid: (0, 0))
    monkeypatch.setattr(fu.vision, "has_pending_approval_rows", lambda *a: False)
    monkeypatch.setattr(fu, "selected_y", lambda image, grid: 5)
    monkeypatch.setattr(fu, "read_selected_row", read_row)
    monkeypatch.setattr(fu, "invoice_state", lambda image: False)
    monkeypatch.setattr(fu, "_downloaded_before", lambda folder: None)
    monkeypatch.setattr(fu, "_set_aside", lambda folder: None)
    monkeypatch.setattr(fu, "_export_attachments", export)
    monkeypatch.setattr(fu, "_next_row", next_row)
    monkeypatch.setattr(fu, "write_report", lambda path, report: None)
    state["tmp"] = tmp_path
    return state


def _run(world, **kw):
    return fu.run_follow_up(
        _Screen(), None, date(2026, 1, 1), date(2026, 1, 7), world["tmp"], **kw
    )


def test_error_without_recover_propagates(world):
    world["fail"]["2"] = 1
    with pytest.raises(ScreenError):
        _run(world)


def test_retry_measurement_in_same_session(world):
    world["fail"]["2"] = 1
    asked = []

    def recover(where, reason, options):
        asked.append((where, reason))
        return "tentar"

    report = _run(world, recover=recover)
    assert [m.medicao for m in report] == ["1", "2", "3"]
    assert all(m.situacao == "baixado" for m in report)
    assert len(asked) == 1 and "janela não abriu" in asked[0][1]
    assert world["prepared"] == 1  # no new filter pass


def test_skip_measurement_keeps_going(world):
    world["fail"]["2"] = 5
    report = _run(world, recover=lambda *a: "pular")
    assert {m.medicao: m.situacao for m in report} == {"1": "baixado", "2": "erro", "3": "baixado"}


def test_go_back_filters_again_once(world):
    world["fail"]["2"] = 1
    answers = iter(["voltar"])
    report = _run(world, recover=lambda *a: next(answers))
    assert world["prepared"] == 2
    assert [m.medicao for m in report] == ["1", "2", "3"]


def test_stop_choice_raises_once(world):
    world["fail"]["2"] = 5
    calls = []

    def recover(where, reason, options):
        calls.append(where)
        return ""

    with pytest.raises(ScreenError):
        _run(world, recover=recover)
    assert len(calls) == 1  # not asked again by the outer step


def test_gate_skip_and_restart(world):
    decisions = iter(["", "pular", "", ""])
    report = _run(world, gate=lambda where: next(decisions, ""))
    assert {m.medicao: m.situacao for m in report}["2"] == "ignorada"
    assert world["exported"] == ["1", "3"]


def test_period_change_starts_new_batch(world):
    world["fail"]["2"] = 1
    folders = []
    periods = iter([(date(2026, 2, 1), date(2026, 2, 7))])

    def recover(where, reason, options):
        assert any(value == "periodo" for value, _ in options)
        return "periodo"

    report = _run(world, recover=recover, new_period=lambda: next(periods))
    assert world["prepared"] == 2  # filtered again with the new dates
    assert [m.medicao for m in report] == ["1", "2", "3"]


def test_period_change_cancelled_retries_measurement(world):
    world["fail"]["2"] = 1
    report = _run(world, recover=lambda *a: "periodo", new_period=lambda: None)
    assert world["prepared"] == 1
    assert [m.medicao for m in report] == ["1", "2", "3"]


def test_period_option_absent_without_panel_support(world):
    world["fail"]["2"] = 1
    seen = []

    def recover(where, reason, options):
        seen.append([value for value, _ in options])
        return "tentar"

    _run(world, recover=recover)
    assert "periodo" not in seen[0]
