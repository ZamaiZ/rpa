"""Read-only view of what the robot left on disk: sessions, events, captures, reports."""

from __future__ import annotations

import csv
import json
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

COMMANDS = ("lancar", "follow-up")
STAGES = (
    "login", "medicoes", "documentos", "inserir", "itens", "gravar_nota", "observacoes",
    "anexos", "cpag", "parcelas", "pagamento", "pergunta", "exportar",
)
REPORTS = ("lancamentos", "resumo", "conferencia")
_SUCCESS_KINDS = {"etapa:fim", "tentativa:ok", "medicao:apta"}
_RESULT_UI = {"ja_lancada": "info", "incerto": "incerto", "pendente": "aviso"}
_MAX_TABLE_ROWS = 2000
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg"}


def next_week(today: date, offset: int = 0) -> tuple[date, date]:
    """Monday to Sunday of the week after `today`, moved by `offset` whole weeks."""
    monday = today + timedelta(days=7 - today.weekday()) + timedelta(weeks=offset)
    return monday, monday + timedelta(days=6)


def ui_level(record: dict) -> str:
    level = record.get("nivel")
    if level == "ERRO":
        return "erro"
    if level == "WARN":
        return "aviso"
    kind = record.get("tipo", "")
    if kind in _SUCCESS_KINDS:
        return "sucesso"
    if kind == "resultado":
        result = str(record.get("resultado", ""))
        if result.startswith("ap_"):
            return "sucesso"
        if result.startswith("nota_gravada"):
            return "aviso"
        return _RESULT_UI.get(result, "info")
    if kind == "pergunta:aberta" or kind.startswith("captcha"):
        return "aviso"
    return "info"


def read_events(folder: Path, after: int = 0, limit: int = 2000) -> tuple[list[dict], int]:
    """Events starting at byte `after`; returns them with the offset to continue from."""
    path = folder / "run.jsonl"
    if not path.is_file():
        return [], after
    events: list[dict] = []
    with path.open("rb") as handle:
        handle.seek(after)
        position = after
        for raw in handle:
            if not raw.endswith(b"\n"):
                break  # line still being written
            position += len(raw)
            try:
                record = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                continue
            if isinstance(record, dict):
                record["ui"] = ui_level(record)
                events.append(record)
            if len(events) >= limit:
                break
    return events, position


def _summarise(events: list[dict]) -> dict:
    start = next((e for e in events if e.get("tipo") == "execucao:inicio"), {})
    results = Counter(str(e.get("resultado")) for e in events if e.get("tipo") == "resultado")
    levels = Counter(e.get("nivel") for e in events)
    stages_done = [e.get("etapa") for e in events if e.get("tipo") == "etapa:fim"]
    failed = any(e.get("tipo") in {"parou", "login:falhou"} for e in events)
    finished = any(e.get("tipo") == "RESUMO" for e in events)
    last = events[-1] if events else {}
    return {
        "inicio": start.get("inicio"),
        "fim": start.get("fim"),
        "limite": start.get("limite"),
        "medicao": start.get("medicao"),
        "ensaio": bool(start.get("ate")),
        "resultados": dict(results),
        "avisos": levels.get("WARN", 0),
        "erros": levels.get("ERRO", 0),
        "eventos": len(events),
        "etapas_concluidas": [s for s in dict.fromkeys(stages_done) if s],
        "etapa_atual": last.get("etapa"),
        "falhou": failed,
        "finalizada": finished,
        "ultimo_evento": last.get("ts"),
        "duracao_s": last.get("t"),
    }


def session_status(summary: dict, *, running: bool) -> str:
    if running:
        return "em_andamento"
    if summary["falhou"] or (summary["erros"] and not summary["finalizada"]):
        return "falhou"
    if summary["resultados"].get("incerto"):
        return "incerto"
    if not summary["finalizada"]:
        return "interrompida"
    return "concluida_com_avisos" if summary["avisos"] or summary["erros"] else "concluida"


def list_sessions(data_dir: Path, running: tuple[str, str] | None = None) -> list[dict]:
    """Newest first. `running` is (command, session id) of the live run, if any."""
    sessions: list[dict] = []
    for command in COMMANDS:
        base = data_dir / command
        if not base.is_dir():
            continue
        for folder in base.iterdir():
            if not (folder / "run.jsonl").is_file():
                continue
            events, _ = read_events(folder, 0, 50_000)
            summary = _summarise(events)
            sessions.append(
                {
                    "id": folder.name,
                    "comando": command,
                    "status": session_status(summary, running=running == (command, folder.name)),
                    **summary,
                }
            )
    sessions.sort(key=lambda item: item["id"], reverse=True)
    return sessions


def session_folder(data_dir: Path, command: str, session_id: str) -> Path:
    if command not in COMMANDS or not session_id or "/" in session_id or "\\" in session_id or ".." in session_id:
        raise FileNotFoundError("sessão inválida")
    folder = data_dir / command / session_id
    if not (folder / "run.jsonl").is_file():
        raise FileNotFoundError("sessão não encontrada")
    return folder


def _siblings_for(data_dir: Path, command: str, session_id: str) -> list[Path]:
    """Capture folders (no run.jsonl) created while this session was the newest one."""
    base = data_dir / command
    names = sorted(item.name for item in base.iterdir() if item.is_dir())
    sessions = [name for name in names if (base / name / "run.jsonl").is_file()]
    later = [name for name in sessions if name > session_id]
    upper = later[0] if later else "99999999-999999"
    return [base / name for name in names if name not in sessions and session_id <= name < upper]


def list_captures(data_dir: Path, command: str, session_id: str) -> list[dict]:
    folder = session_folder(data_dir, command, session_id)
    roots = [folder, folder / "acoes", *_siblings_for(data_dir, command, session_id)]
    captures: list[dict] = []
    for root in roots:
        if not root.is_dir():
            continue
        for file in sorted(root.iterdir()):
            if file.suffix.lower() not in IMAGE_SUFFIXES:
                continue
            kind = "falha" if file.name.startswith("falha") else ("acao" if root.name == "acoes" else "passo")
            captures.append(
                {
                    "nome": file.name,
                    "tipo": kind,
                    "caminho": file.relative_to(data_dir).as_posix(),
                    "tamanho": file.stat().st_size,
                    "modificado": file.stat().st_mtime,
                }
            )
    captures.sort(key=lambda item: item["modificado"])
    return captures


def read_actions(data_dir: Path, command: str, session_id: str, limit: int = 5000) -> list[dict]:
    rows: list[dict] = []
    for sibling in _siblings_for(data_dir, command, session_id):
        path = sibling / "acoes.jsonl"
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
            if len(rows) >= limit:
                return rows
    return rows


def resolve_under(base: Path, relative: str) -> Path:
    """`relative` inside `base`; anything that escapes it is refused."""
    target = (base / relative).resolve()
    if base.resolve() not in target.parents:
        raise FileNotFoundError("caminho fora da pasta de dados")
    if not target.is_file():
        raise FileNotFoundError("arquivo não encontrado")
    return target


def period_folder(download_dir: Path, first: str, last: str) -> Path:
    return download_dir / f"{first}_a_{last}"


def read_reports(download_dir: Path, first: str | None, last: str | None) -> dict:
    """The CSV reports of a period, as tables."""
    if not first or not last:
        return {"pasta": None, "tabelas": {}}
    folder = period_folder(download_dir, first, last)
    tables: dict[str, dict] = {}
    for name in REPORTS:
        path = folder / f"{name}.csv"
        if not path.is_file():
            continue
        with path.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle, delimiter=";")
            rows = []
            for index, row in enumerate(reader):
                if index >= _MAX_TABLE_ROWS:
                    break
                rows.append({key: value for key, value in row.items() if key})
            tables[name] = {"colunas": list(reader.fieldnames or []), "linhas": rows}
    return {"pasta": str(folder), "tabelas": tables}
