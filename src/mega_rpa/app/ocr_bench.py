"""Compare the two screen readers on saved screenshots, without opening the Mega.

    python -m mega_rpa.app.ocr_bench .local/lancar [--cada 3] [--detalhes]

For every label the robot looks for and every number on screen, it reports what
each engine saw. Screenshots hold real company data, so run it locally only.
"""

from __future__ import annotations

import argparse
import re
import sys
import time
from pathlib import Path

import cv2

from ..adapters.mega import vision, winocr


LABELS = (
    "CONTRATOS", "DOCUMENTOS", "MEDIÇÕES", "AFM", "Contrato", "Fornecedor", "Medição",
    "Dt. Emissão", "Dt. Medição", "Campo", "Tipo", "Valor", "DOCUMENTO", "ITENS MEDIÇÃO",
    "OBSERVAÇÕES", "Cód. Medição", "Nr. Documento", "Tipo Doc. (Fiscal)",
    "Tipo Doc. (Financeiro)", "Série", "Dt. Entrada", "Dt. Competência", "Cond.Pagto.",
    "Valor Total Nota", "Receber todos", "Selecionar", "Confirmar", "Cancelar", "Sim", "Não",
    "OK", "Obs. Financeira", "Anexos", "Origem anexo", "Descrição", "Nova pasta", "Nome:",
    "Gerar Parcelas", "Dia da Semana", "Cobrança", "EDIÇÃO", "Vencimento", "Boleto",
    "Linha Digitável", "Código de Barras", "Conta Corrente", "Justificativa da Liberação",
    "Favoritos",
)
# Money, dates and numbers of four digits or more: what the validations compare.
_VALUES = re.compile(r"\d{2}/\d{2}/\d{4}|\d{1,3}(?:\.\d{3})*,\d{2}|(?<![\d.,/])\d{4,}(?![\d.,/])")


def _values(boxes) -> set[str]:
    return {found for box in boxes for found in _VALUES.findall(box.text)}


def _labels(boxes) -> dict[str, vision.Box]:
    found = {}
    for label in LABELS:
        matches = vision.match_text(boxes, label)
        if matches:
            found[label] = min(matches, key=lambda box: (box.y, box.x))
    return found


def _timed(read):
    started = time.perf_counter()
    boxes = read()
    return boxes, time.perf_counter() - started


def _rapidocr_only(images: list[Path]) -> int:
    """Per screenshot: seconds, labels and values found. Compare the totals with a Windows run."""
    print("OCR do Windows indisponível: medindo só o RapidOCR (motor único fora do Windows).")
    total, label_count, value_count = 0.0, 0, 0
    for path in images:
        image = cv2.imread(str(path))
        boxes, took = _timed(lambda: vision.read_screen(image))
        total += took
        label_count += len(_labels(boxes))
        value_count += len(_values(boxes))
        print(f"  {path.parent.name}/{path.name}: {took:.1f}s, {len(_labels(boxes))} rótulos, {len(_values(boxes))} valores")
    count = len(images)
    print(f"{count} capturas; tempo médio {total / count:.2f}s; rótulos {label_count}; valores {value_count}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("pastas", nargs="+", type=Path)
    parser.add_argument("--cada", type=int, default=1, help="usa uma captura a cada N")
    parser.add_argument("--detalhes", action="store_true", help="mostra o que só um motor leu")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    images = sorted(path for folder in args.pastas for path in folder.rglob("*.png"))[:: args.cada]
    if not images:
        print("Nenhuma captura encontrada.")
        return 1
    if not winocr.available():
        # Linux/Docker: RapidOCR is the only engine, so report what it reads and how long it takes.
        return _rapidocr_only(images)

    seconds = [0.0, 0.0]
    totals = {"rótulos": [0, 0, 0], "valores": [0, 0, 0]}  # both, only fast, only accurate
    offsets: list[tuple[int, int]] = []
    for path in images:
        image = cv2.imread(str(path))
        fast, took_fast = _timed(lambda: vision.read_screen(image))
        vision._ocr_engine(False).text_rec._seen.clear()
        with vision.accurate():
            careful, took_careful = _timed(lambda: vision.read_screen(image))
        seconds[0] += took_fast
        seconds[1] += took_careful
        quick, slow = _labels(fast), _labels(careful)
        for kind, mine, theirs in (
            ("rótulos", set(quick), set(slow)),
            ("valores", _values(fast), _values(careful)),
        ):
            totals[kind][0] += len(mine & theirs)
            totals[kind][1] += len(mine - theirs)
            totals[kind][2] += len(theirs - mine)
            if args.detalhes and mine ^ theirs:
                print(
                    f"  {path.parent.name}/{path.name} {kind}: "
                    f"só rápido {sorted(mine - theirs)}; só preciso {sorted(theirs - mine)}"
                )
        offsets += [
            (
                (quick[label].x - quick[label].width // 2) - (slow[label].x - slow[label].width // 2),
                quick[label].y - slow[label].y,
            )
            for label in set(quick) & set(slow)
            if abs(quick[label].y - slow[label].y) <= 20 and abs(quick[label].x - slow[label].x) <= 40
        ]

    count = len(images)
    print(f"{count} capturas")
    print(f"tempo médio: rápido {seconds[0] / count:.2f}s, preciso {seconds[1] / count:.2f}s")
    for kind, (both, only_fast, only_careful) in totals.items():
        print(f"{kind}: nos dois {both}, só no rápido {only_fast}, só no preciso {only_careful}")
    if offsets:
        for axis, name in ((0, "borda esquerda"), (1, "altura")):
            moved = sorted(offset[axis] for offset in offsets)
            low, high = moved[len(moved) // 50], moved[-1 - len(moved) // 50]
            print(f"diferença de posição, {name}: {low} a {high} px (96% dos rótulos)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
