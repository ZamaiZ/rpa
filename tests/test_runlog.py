import json

import pytest

from mega_rpa.observability import runlog


@pytest.fixture(autouse=True)
def _reset():
    runlog.close()
    yield
    runlog.close()


def test_events_written_text_and_jsonl(tmp_path):
    runlog.start(tmp_path, echo=False)
    runlog.set_context(etapa="x", tentativa=2)
    runlog.event("clique", alvo="a", x=1)
    runlog.close()
    assert "clique" in (tmp_path / "run.log").read_text(encoding="utf-8")
    rec = [json.loads(l) for l in (tmp_path / "run.jsonl").read_text(encoding="utf-8").splitlines()][-1]
    assert rec["etapa"] == "x" and rec["tentativa"] == 2 and rec["x"] == 1


def test_secret_keys_masked(tmp_path):
    runlog.start(tmp_path, echo=False)
    runlog.event("login", senha="abc123", usuario="u")
    runlog.close()
    text = (tmp_path / "run.log").read_text(encoding="utf-8")
    assert "abc123" not in text and "***" in text


def test_span_logs_failure_and_reraises(tmp_path):
    runlog.start(tmp_path, echo=False)
    with pytest.raises(ValueError):
        with runlog.span("etapa", category="t"):
            raise ValueError("boom")
    runlog.close()
    text = (tmp_path / "run.log").read_text(encoding="utf-8")
    assert "etapa:inicio" in text and "etapa:falhou" in text and "boom" in text


def test_events_before_start_are_flushed(tmp_path):
    runlog.event("cedo", a=1)
    runlog.start(tmp_path, echo=False)
    runlog.close()
    assert "cedo" in (tmp_path / "run.log").read_text(encoding="utf-8")


def test_same_folder_marks_resume(tmp_path):
    runlog.start(tmp_path, echo=False)
    runlog.start(tmp_path, echo=False)
    runlog.close()
    assert "RETOMADA" in (tmp_path / "run.log").read_text(encoding="utf-8")
