import json
import os
import threading
import time
from datetime import date

import pytest
from fastapi.testclient import TestClient

from mega_rpa.app import control
from mega_rpa.ui import runs
from mega_rpa.ui.runner import RunnerError, build_args
from mega_rpa.ui.server import create_app


def _write_session(base, command="lancar", session="20261201-100000", extra=()):
    folder = base / command / session
    folder.mkdir(parents=True)
    events = [
        {"ts": "2026-12-01T10:00:00.000", "t": 0.1, "nivel": "INFO", "tipo": "execucao:inicio",
         "comando": command, "inicio": "2026-12-07", "fim": "2026-12-13", "limite": 1},
        {"ts": "2026-12-01T10:00:01.000", "t": 1.0, "nivel": "INFO", "tipo": "etapa:fim", "etapa": "medicoes"},
        {"ts": "2026-12-01T10:00:02.000", "t": 2.0, "nivel": "WARN", "tipo": "retry", "etapa": "itens"},
        {"ts": "2026-12-01T10:00:03.000", "t": 3.0, "nivel": "INFO", "tipo": "resultado", "resultado": "ap_123"},
        {"ts": "2026-12-01T10:00:04.000", "t": 4.0, "nivel": "INFO", "tipo": "RESUMO"},
        *extra,
    ]
    (folder / "run.jsonl").write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")
    (folder / "run.log").write_text("log\n", encoding="utf-8")
    return folder


@pytest.fixture
def client(tmp_path, monkeypatch):
    (tmp_path / "config.local.json").write_text(
        json.dumps({"paths": {"data_dir": ".local"}, "orion": {"download_dir": "dl"}}), encoding="utf-8"
    )
    monkeypatch.chdir(tmp_path)
    return TestClient(create_app(tmp_path), base_url="http://localhost"), tmp_path


def test_next_week_offsets():
    assert runs.next_week(date(2026, 12, 9)) == (date(2026, 12, 14), date(2026, 12, 20))
    assert runs.next_week(date(2026, 12, 9), 1)[0] == date(2026, 12, 21)
    assert runs.next_week(date(2026, 12, 9), -1)[0] == date(2026, 12, 7)


def test_ui_levels():
    assert runs.ui_level({"nivel": "ERRO"}) == "erro"
    assert runs.ui_level({"nivel": "INFO", "tipo": "etapa:fim"}) == "sucesso"
    assert runs.ui_level({"nivel": "INFO", "tipo": "resultado", "resultado": "incerto"}) == "incerto"
    assert runs.ui_level({"nivel": "INFO", "tipo": "resultado", "resultado": "ap_9"}) == "sucesso"


def test_build_args():
    assert build_args({"acao": "lancar", "limite": 2, "inicio": "14/12/2026", "fim": "20/12/2026"}) == [
        "lancar", "--inicio", "14/12/2026", "--fim", "20/12/2026", "--limite", "2",
    ]
    assert build_args({"acao": "lancar", "todas": True}) == ["lancar", "--todas"]
    assert build_args({"acao": "lancar", "ensaio": True, "limite": 1})[-2:] == ["--ate", "itens"]
    for bad in (
        {"acao": "rm"}, {"acao": "lancar", "inicio": "14/12/2026"}, {"acao": "lancar", "inicio": "x", "fim": "y"},
        {"acao": "lancar", "ensaio": True, "limite": 3}, {"acao": "lancar", "medicao": "1; calc"},
        {"acao": "lancar", "limite": 0}, {"acao": "simulate", "cenario": "x"},
    ):
        with pytest.raises(RunnerError):
            build_args(bad)


def test_control_ask_without_panel_uses_input(monkeypatch):
    monkeypatch.delenv(control.CONTROL_ENV, raising=False)
    monkeypatch.setattr("builtins.input", lambda prompt: "r")
    assert control.ask("?", (("r", "Retomar"),)) == "r"


def test_control_ask_with_panel(tmp_path, monkeypatch):
    monkeypatch.setenv(control.CONTROL_ENV, str(tmp_path))
    result = {}
    thread = threading.Thread(target=lambda: result.update(v=control.ask("ok?", (("r", "R"), ("", "F")))))
    thread.start()
    for _ in range(50):
        if (tmp_path / control.QUESTION).exists():
            break
        time.sleep(0.05)
    question = json.loads((tmp_path / control.QUESTION).read_text(encoding="utf-8"))
    (tmp_path / control.ANSWER).write_text(json.dumps({"id": question["id"], "resposta": "r"}), encoding="utf-8")
    thread.join(5)
    assert result["v"] == "r"
    assert not (tmp_path / control.QUESTION).exists()


def test_control_stop_answers_close_and_raises(tmp_path, monkeypatch):
    monkeypatch.setenv(control.CONTROL_ENV, str(tmp_path))
    (tmp_path / control.STOP_FLAG).write_text("1")
    assert control.ask("?", (("r", "R"), ("", "F"))) == ""
    with pytest.raises(control.StopRequested):
        control.raise_if_stopped()


def test_sessions_listing_and_detail(client):
    http, root = client
    _write_session(root / ".local")
    listing = http.get("/api/sessoes").json()["sessoes"]
    assert listing[0]["id"] == "20261201-100000" and listing[0]["status"] == "concluida_com_avisos"
    assert listing[0]["resultados"] == {"ap_123": 1}
    detail = http.get("/api/sessoes/lancar/20261201-100000").json()
    assert detail["avisos"] == 1 and detail["etapas_concluidas"] == ["medicoes"]
    events = http.get("/api/sessoes/lancar/20261201-100000/eventos").json()
    assert len(events["eventos"]) == 5 and events["eventos"][2]["ui"] == "aviso"
    again = http.get(f"/api/sessoes/lancar/20261201-100000/eventos?after={events['proximo']}").json()
    assert again["eventos"] == []


def test_partial_last_line_is_not_read(client):
    http, root = client
    folder = _write_session(root / ".local")
    with (folder / "run.jsonl").open("ab") as handle:
        handle.write(b'{"tipo": "meio')
    assert len(http.get("/api/sessoes/lancar/20261201-100000/eventos").json()["eventos"]) == 5


def test_captures_and_file_safety(client):
    http, root = client
    folder = _write_session(root / ".local")
    (folder / "acoes").mkdir()
    (folder / "acoes" / "001-x.png").write_bytes(b"\x89PNG")
    (folder / "falha-1.png").write_bytes(b"\x89PNG")
    (root / "secret.txt").write_text("nope")
    caps = http.get("/api/sessoes/lancar/20261201-100000/capturas").json()["capturas"]
    assert {c["tipo"] for c in caps} == {"acao", "falha"}
    assert http.get("/api/arquivo", params={"rel": caps[0]["caminho"]}).status_code == 200
    assert http.get("/api/arquivo", params={"rel": "../secret.txt"}).status_code == 404
    assert http.get("/api/arquivo", params={"rel": "lancar/20261201-100000/run.log"}).status_code == 403
    assert http.get("/api/sessoes/lancar/..%2F..").status_code in (404, 422)


def test_reports_read_csv(client):
    http, root = client
    _write_session(root / ".local")
    period = root / "dl" / "2026-12-07_a_2026-12-13"
    period.mkdir(parents=True)
    (period / "lancamentos.csv").write_text(
        "quando;contrato;resultado\n2026-12-01;C1;ap_123\n", encoding="utf-8-sig"
    )
    data = http.get("/api/sessoes/lancar/20261201-100000/relatorios").json()
    assert data["tabelas"]["lancamentos"]["linhas"][0]["resultado"] == "ap_123"


def test_settings_roundtrip_and_validation(client):
    http, root = client
    current = http.get("/api/configuracoes").json()["config"]
    current["orion"]["holidays"] = ["2026-12-25"]
    saved = http.put("/api/configuracoes", json={"config": current})
    assert saved.status_code == 200 and saved.json()["efetiva"]["feriados"] == ["2026-12-25"]
    bad = http.put("/api/configuracoes", json={"config": {"orion": {"url": "http://x"}}})
    assert bad.status_code == 422
    secret = http.put("/api/configuracoes", json={"config": {"orion": {"password": "x"}}})
    assert secret.status_code == 422
    assert json.loads((root / "config.local.json").read_text(encoding="utf-8"))["orion"]["holidays"] == ["2026-12-25"]


def test_foreign_host_refused(client):
    http, _ = client
    assert http.get("/api/semana", headers={"host": "evil.example"}).status_code == 403
    assert http.post("/api/execucao/parar", headers={"origin": "https://evil.example"}).status_code == 403


def test_runner_idle_and_stop_without_job(client):
    http, _ = client
    assert http.get("/api/estado").json()["robo"]["estado"] == "ocioso"
    assert http.post("/api/execucao/parar").status_code == 409


def test_answer_validates_against_open_question(client):
    http, root = client
    control_dir = root / ".local" / "ui" / "control"
    control_dir.mkdir(parents=True)
    assert http.post("/api/execucao/responder", json={"resposta": "r"}).status_code == 409
    (control_dir / "pergunta.json").write_text(
        json.dumps({"id": "abc", "prompt": "?", "alert": True, "options": [{"value": "r", "label": "R"}, {"value": "", "label": "F"}]}),
        encoding="utf-8",
    )
    assert http.post("/api/execucao/responder", json={"resposta": "x"}).status_code == 409
    assert http.post("/api/execucao/responder", json={"resposta": "r"}).status_code == 200
    assert json.loads((control_dir / "resposta.json").read_text(encoding="utf-8")) == {"id": "abc", "resposta": "r"}


def test_runner_environment_is_unbuffered(tmp_path):
    from mega_rpa.ui.runner import Runner

    env = Runner(tmp_path, tmp_path)._environment()
    assert env["PYTHONUNBUFFERED"] == "1"


def test_skipped_measurements_are_listed_and_forgotten(tmp_path, monkeypatch):
    monkeypatch.setenv(control.ENV_VAR if hasattr(control, "ENV_VAR") else "MEGA_RPA_CONTROL_DIR", str(tmp_path))
    control.record_skipped("41004", "5640", "34176", "sem boleto", "21/12/2026", "27/12/2026")
    control.record_skipped("41005", "5641", "", "valor diferente", "21/12/2026", "27/12/2026")
    control.record_skipped("41004", "5640", "34176", "de novo", "21/12/2026", "27/12/2026")
    items = control.read_skipped(tmp_path)
    assert [i["medicao"] for i in items] == ["41005", "41004"]  # same measurement is not duplicated
    assert items[-1]["motivo"] == "de novo"
    control.forget_skipped("41004")
    assert [i["medicao"] for i in control.read_skipped(tmp_path)] == ["41005"]
    control.forget_skipped()
    assert control.read_skipped(tmp_path) == []
