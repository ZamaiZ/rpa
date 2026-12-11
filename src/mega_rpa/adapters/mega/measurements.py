"""Medições: check the measurement and copy the release justification. Read-only."""

from __future__ import annotations

import re

from ...observability import runlog
from ...errors import BusinessException, Divergence, ScreenError
from . import forms, vision
from .forms import Entry
from .screen import RemoteScreen
from .vision import normalize


def _same_text(lines: list[str], copied: str) -> bool:
    """The copy is this justification when most of its plain words are in it."""
    from .invoices import pasted_tokens

    tokens = pasted_tokens("\n".join(lines), limit=12)
    if not copied or not tokens:
        return False
    found = sum(1 for token in tokens if token in normalize(copied))
    return found >= max(2, int(len(tokens) * 0.6))


def _module(boxes) -> bool:
    return forms.has_tab(boxes, "CONTRATOS") and forms.has_tab(boxes, "AFM")


_CITED = re.compile(
    r"\b(?:NFS?-?E?S?|NOTA(?:\s+FISCAL)?)\s*(?:N[º°O.]{0,2})?\s*[:\-]?\s*(\d[\d.]{0,11})(?![\d/])",
    re.IGNORECASE,
)


def cited_invoices(text: str) -> set[int]:
    """Invoice numbers written in the justification, such as "NFES: 11053"."""
    return {int(found.replace(".", "")) for found in _CITED.findall(text)}


def justification_lines(boxes, label) -> list[str]:
    """Text inside the justification box, below its title."""
    start = forms.left(label)
    inside = [
        box
        for box in boxes
        if label.y + 12 < box.y < label.y + 100 and start - 15 <= forms.left(box) < start + 300
    ]
    return [box.text for box in sorted(inside, key=lambda b: (b.y, b.x))]


def _find_measurement(screen: RemoteScreen, entry: Entry) -> None:
    forms.open_module(screen, "Medições", _module)
    forms.select_contract(screen, entry.contrato)
    _show_measurements_tab(screen)
    header = forms.wait_label(screen, "Fornecedor", area=forms.TOP)
    y = _find_row(screen, header, entry.medicao)
    image = screen.capture()

    def read_row() -> str:
        return forms.row_text(vision.read_strip(image, y), y)

    def matching():
        text = read_row()
        value = forms.money(entry.amount) in text
        return text if value and normalize(entry.fornecedor)[:10] in normalize(text) else None

    row = vision.confirm(matching) or read_row()
    if forms.money(entry.amount) not in row and not forms.waived(entry, "valor_medicao"):
        screen.save_failure("divergencia-valor-medicao")
        raise Divergence(
            "valor_medicao", f"o valor da medição na tela não é {forms.money(entry.amount)}: {row}",
            campo="valor da medição", esperado=forms.money(entry.amount), lido=row, fix="amount",
        )
    if normalize(entry.fornecedor)[:10] not in normalize(row) and not forms.waived(entry, "fornecedor"):
        screen.save_failure("divergencia-fornecedor")
        raise Divergence(
            "fornecedor", f"o fornecedor na tela não confere: {row}",
            campo="fornecedor", esperado=entry.fornecedor, lido=row,
        )
    screen.click(header.x, y)
    screen.wait_stable()
    screen.press("Alt+e")  # Editar
    entry.measurement_opened = True


def _find_row(screen: RemoteScreen, header, medicao: str) -> int:
    """Height of the measurement in the full list of the contract, without searching.

    Only the "Medição" column is read, which is fast and cannot match a contract number.
    """
    column = forms.wait_label(
        screen, "Medição", where=lambda b: abs(b.y - header.y) <= 8, area=forms.TOP
    )

    def look() -> tuple[int | None, list[str]]:
        image = screen.wait_stable()
        area = (column.x - 50, column.y + 10, column.x + 50, image.shape[0])
        y = vision.confirm(lambda: forms.row_y(forms.read(image, area), column.y, medicao))
        return y, [box.text for box in forms.read(image, area)]

    y, seen = look()
    runlog.event("medicao:procurar_linha", medicao=medicao, visivel=y is not None)
    if y is None:
        # Not in the visible part: go to the top of the list, then page down.
        screen.scroll(column.x, column.y + 100, -20000)
        previous: list[str] = []
        for page_n in range(80):
            y, seen = look()
            runlog.event("medicao:pagina_lista", pagina=page_n, achou=y is not None, linhas=len(seen))
            if y is not None or seen == previous:
                break
            previous = seen
            screen.scroll(column.x, column.y + 100, 300)
    if y is None:
        raise BusinessException(f"a medição {medicao} não aparece na lista do contrato")
    return y


def _show_measurements_tab(screen: RemoteScreen) -> None:
    """The filtered-contracts tab may appear late and push MEDIÇÕES to the right."""
    forms.click_label(screen, "MEDIÇÕES", area=forms.TOP, where=forms.is_tab, target="aba_medicoes")
    try:
        forms.wait_label(screen, "Dt. Medição", timeout=20, area=forms.TOP)
    except ScreenError:
        forms.click_label(screen, "MEDIÇÕES", area=forms.TOP, where=forms.is_tab, target="aba_medicoes")
        forms.wait_label(screen, "Dt. Medição", area=forms.TOP)


def item_rows(boxes, header) -> list:
    """The grid rows of "Itens do Contrato": the small whole numbers under "Seq.", top to bottom."""
    rows: list = []
    for box in sorted(boxes, key=lambda b: b.y):
        inside = header.x - 40 <= box.x <= header.x + 90 and header.y + 8 < box.y < header.y + 110
        if inside and re.fullmatch(r"\d{1,3}", box.text.strip()):
            if not rows or box.y - rows[-1].y > 7:
                rows.append(box)
    return rows


def pick_justification(candidates: list[tuple[str, set[int]]], number: int, *, any_text: bool = False):
    """Index of the first release text that is not empty and cites this invoice; None if none does.

    `any_text` (the operator waived the cited-invoice check) accepts the first non-empty one.
    Returns (index, reasons) where reasons explain each rejected row.
    """
    reasons: list[str] = []
    for index, (text, cited) in enumerate(candidates, 1):
        if not text.strip():
            reasons.append(f"item {index}: justificativa vazia")
        elif any_text or number in cited:
            return index - 1, reasons
        elif cited:
            reasons.append(f"item {index}: cita a nota {', '.join(map(str, sorted(cited)))}")
        else:
            reasons.append(f"item {index}: não cita nenhuma nota")
    return None, reasons


def _read_release(screen: RemoteScreen, title) -> tuple[list[str], str]:
    """The release tab of the selected item: text lines read, and what Ctrl+C copied."""
    screen.press("Alt+b")  # LIBERAÇÃO
    label = forms.reveal(screen, "Justificativa da Liberação", title.x, title.y + 250)
    image = screen.wait_stable()
    with vision.accurate():  # this text may be typed back into the note
        lines = justification_lines(forms.read(image), label)
    if not lines:
        return [], ""
    screen.go("justificativa_texto", lambda: (label.x, label.y + 50))
    screen.press("Control+a")
    screen.press("Control+c")
    copied = ""
    for _ in range(3):  # the remote clipboard reaches the browser a moment after Ctrl+C
        screen.pause(0.5)
        try:
            copied = screen.page.evaluate("navigator.clipboard.readText()")
        except Exception:
            copied = ""
        if copied:
            break
    # Keep it only when it is clearly this text and not something older.
    return lines, copied if _same_text(lines, copied) else ""


def read_justification(screen: RemoteScreen, entry: Entry) -> None:
    def window(boxes):
        return forms.window_title(boxes, "Medições")

    # Looking for an open window reads the whole screen; only a resumed run can have one.
    if not entry.measurement_opened or forms.look(screen.capture(), window) is None:
        _find_measurement(screen, entry)
    title = forms.wait(screen, window, "janela da medição")
    forms.check_spe(screen, title, entry)
    screen.wait_stable(settle_seconds=0.5)

    def header(boxes):
        return forms.find(boxes, "Seq.", lambda b: 150 < b.y - title.y < 400)

    forms.click_label(
        screen, "Itens do Contrato", where=lambda b: 100 < b.y - title.y < 260, timeout=15,
    )
    boxes = forms.read(screen.wait_stable())
    seq = header(boxes)
    rows = item_rows(boxes, seq) if seq is not None else []
    runlog.event("medicao:itens_do_contrato", total=len(rows))
    candidates: list[tuple[str, set[int]]] = []
    texts: list[tuple[list[str], str]] = []
    chosen = None
    for index, row in enumerate(rows or [None], 1):
        if row is not None:
            if index > 1:  # back to the grid, then the next item
                forms.click_label(
                    screen, "Itens do Contrato", where=lambda b: 100 < b.y - title.y < 260, timeout=15,
                )
            screen.click(row.x, row.y)
            screen.wait_stable()
        lines, copied = _read_release(screen, title)
        text = copied or "\n".join(lines)
        texts.append((lines, copied))
        candidates.append((text, cited_invoices(text)))
        chosen, reasons = pick_justification(
            candidates, int(entry.number), any_text=forms.waived(entry, "nota_citada"),
        )
        runlog.event(
            "medicao:liberacao_item", indice=index, total=max(len(rows), 1), aceita=chosen is not None,
            motivo=reasons[-1] if reasons and chosen is None else "",
        )
        print(f"    liberação, item {index}/{max(len(rows), 1)}: "
              + ("justificativa usada" if chosen is not None else (reasons[-1] if reasons else "")))
        if chosen is not None:
            break
    if chosen is None:
        forms.close_window(screen, title)
        forms.wait_closed(screen, window, "fechamento da medição", timeout=60)
        raise BusinessException(
            "justificativa da liberação não encontrada em nenhum dos "
            f"{len(candidates)} item(ns) do contrato ({'; '.join(reasons)})"
        )
    entry.justification, entry.clipboard = texts[chosen]
    text = entry.clipboard or "\n".join(entry.justification)
    folder = getattr(entry, "folder", None)
    if folder is not None:
        (folder / "justificativa.txt").write_text(text, encoding="utf-8")
    cited = cited_invoices(text)
    forms.close_window(screen, title)
    forms.wait_closed(screen, window, "fechamento da medição", timeout=60)
    if cited and int(entry.number) not in cited and not forms.waived(entry, "nota_citada"):
        numbers = ", ".join(map(str, sorted(cited)))
        raise Divergence(
            "nota_citada", f"a justificativa cita a nota {numbers}, e a NF baixada é {entry.number}",
            campo="nota citada na justificativa", esperado=str(entry.number), lido=numbers,
        )
