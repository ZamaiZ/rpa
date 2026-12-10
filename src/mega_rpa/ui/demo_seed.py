"""Fake sessions for developing and demoing the panel (dates in 2020, easy to tell apart).

    python -m mega_rpa.ui.demo_seed          create
    python -m mega_rpa.ui.demo_seed --clean  remove everything it created
"""

from __future__ import annotations

import argparse
import csv
import json
import shutil
from datetime import datetime, timedelta
from pathlib import Path

import cv2
import numpy as np

from ..config import load_config
from .runs import STAGES

DEMO_PERIOD = ("2020-12-07", "2020-12-13")
DEMO_IDS = {"lancar": ("20201208-100000", "20201208-143000", "20201209-091500"), "follow-up": ("20201207-080000",)}
STAGE_STEPS = [s for s in STAGES if s not in ("login", "gravar_nota")]


def _shot(path: Path, title: str, hue: int, point: tuple[int, int] | None = None) -> None:
    image = np.full((540, 960, 3), (34, 30, 28), np.uint8)
    cv2.rectangle(image, (0, 0), (960, 44), (70 + hue % 60, 90, 120), -1)
    cv2.putText(image, "MegaERP - " + title, (16, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
    for row in range(6):
        cv2.rectangle(image, (40, 90 + row * 62), (920, 140 + row * 62), (58, 52, 48), -1)
        cv2.rectangle(image, (52, 104 + row * 62), (52 + 120 + hue * 3 % 300, 120 + row * 62), (120, 112, 100), -1)
    if point:
        cv2.circle(image, point, 22, (60, 60, 255), 3)
    path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imencode(".png", image)[1].tofile(path)


def _events(command: str, start: datetime, outcome: str) -> list[dict]:
    rows: list[dict] = []
    clock = start
    seconds = 0.0

    def add(kind: str, level: str = "INFO", gap: float = 1.2, **fields) -> None:
        nonlocal clock, seconds
        clock += timedelta(seconds=gap)
        seconds += gap
        rows.append({"ts": clock.isoformat(timespec="milliseconds"), "t": round(seconds, 3), "delta": gap,
                     "nivel": level, "tipo": kind, **fields})

    add("execucao:inicio", comando=command, inicio=DEMO_PERIOD[0], fim=DEMO_PERIOD[1], limite=2, pasta="demo")
    add("login:portal_preenchido_e_enviado")
    add("captcha:aguardando", gap=2, timeout_s=300)
    add("login:megaerp_clicado", gap=18)
    add("login:mega_enviado", gap=3)
    if command == "follow-up":
        for step in ("filtros", "exportar", "baixar"):
            add("passo", nome=step, segundos=4.2)
        add("resultado", contrato="SEQ18-0042", medicao="311", resultado="baixado")
        add("RESUMO", texto="Tempo por categoria")
        return rows
    for number, (medicao, nota) in enumerate((("311", "9120"), ("312", "9121")), start=1):
        add("medicao:apta", contrato=f"SEQ18-004{number}", medicao=medicao, nota=nota)
        for stage in STAGE_STEPS:
            row = {"etapa": stage, "contrato": f"SEQ18-004{number}", "medicao": medicao}
            add("etapa:inicio", **row)
            add("tentativa:inicio", gap=0.6, tentativa=1, **row)
            if outcome == "problemas" and number == 2 and stage == "anexos":
                add("tentativa:erro", "WARN", gap=3.0, erro="ScreenError: botão Anexar não encontrado", **row)
                add("retry", "WARN", gap=2.0, tentativa=2, **row)
                add("tentativa:ok", gap=2.0, n=2, **row)
            else:
                add("tentativa:ok", gap=1.4, n=1, **row)
            add("etapa:fim", gap=0.4, duracao_s=3.4, **row)
        result = "ap_5871" if number == 1 else ("incerto" if outcome == "incerto" else "pendente")
        reason = "" if number == 1 else "Valor da nota diverge do boleto"
        add("resultado", contrato=f"SEQ18-004{number}", medicao=medicao, nota=nota, resultado=result, motivo=reason)
        if outcome == "problemas" and number == 2:
            add("parou", "ERRO", erro="ScreenError: Janela de CPAG não abriu", traceback="Traceback (most recent call last):\n  ...")
            break
    add("RESUMO", texto="Tempo por categoria — etapa itens: 2x, 8.1s.")
    return rows


def create(data_dir: Path, download_dir: Path) -> None:
    layout = (
        ("lancar", DEMO_IDS["lancar"][0], "ok"),
        ("lancar", DEMO_IDS["lancar"][1], "problemas"),
        ("lancar", DEMO_IDS["lancar"][2], "incerto"),
        ("follow-up", DEMO_IDS["follow-up"][0], "ok"),
    )
    for command, session_id, outcome in layout:
        folder = data_dir / command / session_id
        folder.mkdir(parents=True, exist_ok=True)
        start = datetime.strptime(session_id, "%Y%m%d-%H%M%S")
        records = _events(command, start, outcome)
        (folder / "run.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n", encoding="utf-8")
        (folder / "run.log").write_text("\n".join(f"{r['ts'][11:23]} {r['nivel']:<5} {r['tipo']}" for r in records) + "\n", encoding="utf-8")
        for index, stage in enumerate(STAGE_STEPS[:6], start=1):
            _shot(folder / "acoes" / f"{index:03d}-{stage}-clique.png", stage, index * 17, (200 + index * 90, 130 + index * 40))
        if outcome != "ok":
            _shot(folder / f"falha-{start:%H%M%S}-parou.png", "ERRO - janela inesperada", 5)
        capture = data_dir / command / (datetime.strptime(session_id, "%Y%m%d-%H%M%S") + timedelta(seconds=30)).strftime("%Y%m%d-%H%M%S")
        capture.mkdir(parents=True, exist_ok=True)
        for index, stage in enumerate(STAGE_STEPS, start=1):
            _shot(capture / f"{index:03d}-{stage}.png", stage, index * 11)
        (capture / "acoes.jsonl").write_text(
            "\n".join(json.dumps({"n": i, "tipo": "clique", "alvo": stage, "fonte": "ocr", "ms": 40 + i * 7, "dist_px": 3})
                      for i, stage in enumerate(STAGE_STEPS, start=1)) + "\n", encoding="utf-8")
    period = download_dir / f"{DEMO_PERIOD[0]}_a_{DEMO_PERIOD[1]}"
    period.mkdir(parents=True, exist_ok=True)
    for name, header, rows in (
        ("lancamentos", ["quando", "contrato", "medicao", "nota", "resultado", "motivo"],
         [["2020-12-08 10:04", "SEQ18-0041", "311", "9120", "ap_5871", ""],
          ["2020-12-08 10:11", "SEQ18-0042", "312", "9121", "pendente", "Valor da nota diverge do boleto"],
          ["2020-12-09 09:20", "SEQ18-0043", "313", "9122", "incerto", "Janela de CPAG não abriu"]]),
        ("resumo", ["contrato", "medicao", "fornecedor", "valor", "data_pagamento", "situacao", "arquivos"],
         [["SEQ18-0041", "311", "ACME Engenharia", "12.480,00", "10/12/2020", "baixado", "2"],
          ["SEQ18-0042", "312", "Beta Serviços", "3.200,50", "11/12/2020", "sem_nf", "1"]]),
    ):
        with (period / f"{name}.csv").open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle, delimiter=";")
            writer.writerow(header)
            writer.writerows(rows)


def clean(data_dir: Path, download_dir: Path) -> None:
    for command, ids in DEMO_IDS.items():
        for session_id in ids:
            start = datetime.strptime(session_id, "%Y%m%d-%H%M%S")
            for name in (session_id, (start + timedelta(seconds=30)).strftime("%Y%m%d-%H%M%S")):
                shutil.rmtree(data_dir / command / name, ignore_errors=True)
    shutil.rmtree(download_dir / f"{DEMO_PERIOD[0]}_a_{DEMO_PERIOD[1]}", ignore_errors=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--clean", action="store_true")
    args = parser.parse_args()
    config = load_config(None)
    (clean if args.clean else create)(config.data_dir, config.download_dir)
    print(("Removido" if args.clean else "Criado") + f" em {config.data_dir}")


if __name__ == "__main__":
    main()
