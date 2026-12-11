"""A divergence is a doubt the operator settles; it is not an exception by itself."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import numpy as np
import pytest

from mega_rpa.adapters.mega import forms
from mega_rpa.adapters.mega.vision import Box
from mega_rpa.app import control, launch
from mega_rpa.errors import Divergence, OperatorException

SPE = "SPE 02 INDAIATUBA - PARQUE OLIMPIA EMPREENDIMENTO IMOBILIARIO LTDA"


def _split_title() -> list[Box]:
    # The real reading of NF 497: the OCR cut the title at the double space of "INDAIATUBA  -".
    return [
        Box("S Medições [SPE 02 INDAIATUBA", 250, 14, 160, 14),
        Box("- PARQUE OLIMPIA EMPREENDIMENTO IMOBILIARIO LTDA - Dez/2026] - 8886", 620, 15, 420, 14),
        Box("Outros", 1100, 40, 40, 14),
    ]


def _entry(**extra):
    return forms.Entry(
        contrato="8886", medicao="40303", fornecedor="SIGMA", amount=Decimal("8500.00"), number="497",
        issued_on=date(2026, 12, 1), provider_id="1", customer_name=SPE, due=date(2026, 12, 30), **extra,
    )


class _Screen:
    def __init__(self):
        self.saved = []

    def capture(self):
        return np.zeros((100, 1400, 3), dtype=np.uint8)

    def save_failure(self, label):
        self.saved.append(label)


@pytest.fixture
def reading(monkeypatch):
    holder = SimpleNamespace(boxes=_split_title())
    monkeypatch.setattr(forms, "read", lambda image, area=None: holder.boxes)
    monkeypatch.setattr(forms.vision, "confirm", lambda check: check())
    return holder


def test_split_title_is_joined_and_matches():
    boxes = _split_title()
    first = boxes[0]
    assert not forms.same_branch(first.text, SPE)  # the old check read only this piece
    full = forms.title_text(boxes, first)
    assert "OLIMPIA" in full and full.endswith("8886") and "Outros" not in full
    assert forms.same_branch(full, SPE)


def test_check_spe_passes_on_the_real_split_title(reading):
    forms.check_spe(_Screen(), reading.boxes[0], _entry())


def test_check_spe_raises_a_divergence_for_another_spe(reading):
    reading.boxes[1] = Box("- OUTRA SPE EMPREENDIMENTO LTDA - Dez/2026] - 8886", 620, 15, 420, 14)
    screen = _Screen()
    with pytest.raises(Divergence) as caught:
        forms.check_spe(screen, reading.boxes[0], _entry())
    assert caught.value.kind == "spe" and caught.value.fix == "customer_name"
    assert screen.saved == ["divergencia-spe"]


def test_waived_check_is_skipped(reading):
    reading.boxes[1] = Box("- OUTRA SPE LTDA - Dez/2026] - 8886", 620, 15, 420, 14)
    entry = _entry()
    entry.waived.add("spe")
    forms.check_spe(_Screen(), reading.boxes[0], entry)


def _state(entry, *, writing=False):
    return launch.State(entry=entry, run_id="r1" if writing else None)


def _answers(monkeypatch, *replies):
    asked = []

    def ask(prompt, options=(), *, alert=False, text=None, hint=False):
        asked.append((prompt, [value for value, _ in options], text))
        return replies[len(asked) - 1]

    monkeypatch.setattr(control, "ask", ask)
    return asked


def _divergence():
    return Divergence("spe", "x", campo="SPE", esperado="A", lido="B", fix="customer_name")


def test_follow_anyway_waives_and_notes(monkeypatch):
    entry = _entry()
    asked = _answers(monkeypatch, "seguir")
    launch._decide(_state(entry), _divergence())
    assert "spe" in entry.waived and "seguiu mesmo assim" in entry.notes[0]
    assert "excecao" in asked[0][1] and "seguir" in asked[0][1] and "corrigir:customer_name" in asked[0][1]


def test_exception_only_before_writing(monkeypatch):
    asked = _answers(monkeypatch, "excecao")
    with pytest.raises(OperatorException):
        launch._decide(_state(_entry()), _divergence())
    asked = _answers(monkeypatch, "parar")
    with pytest.raises(control.StopRequested):
        launch._decide(_state(_entry(), writing=True), _divergence())
    assert "excecao" not in asked[0][1]


def test_correct_spe_and_date_then_read_again(monkeypatch):
    entry = _entry()
    _answers(monkeypatch, "corrigir:customer_name", "SPE 09 NOVA", "corrigir:due", "31/12/2026")
    launch._decide(_state(entry), _divergence())
    assert entry.customer_name == "SPE 09 NOVA"
    launch._decide(_state(entry), _divergence())
    assert entry.due == date(2026, 12, 31)


def test_bad_correction_asks_again(monkeypatch):
    entry = _entry()
    asked = _answers(monkeypatch, "corrigir:amount", "abc", "reler")
    launch._decide(_state(entry), _divergence())
    assert entry.amount == Decimal("8500.00") and len(asked) == 3


def test_amount_is_parsed_in_brazilian_format():
    assert launch._parse_fix("amount", "R$ 8.500,50") == Decimal("8500.50")


def test_decision_does_not_use_up_an_attempt(monkeypatch):
    calls = []

    def run(screen, entry):
        calls.append(1)
        if len(calls) <= launch.ATTEMPTS + 2:  # more divergences than attempts
            raise _divergence()

    answers = ["reler"] * (launch.ATTEMPTS + 2)
    monkeypatch.setattr(control, "ask", lambda *a, **k: answers.pop(0))
    step = launch.Step("medicoes", run)
    launch._run_step(_Screen(), _state(_entry()), step, ledger=None)
    assert len(calls) == launch.ATTEMPTS + 3
