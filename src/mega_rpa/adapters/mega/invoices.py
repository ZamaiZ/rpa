"""Documentos: enter the invoice of one measurement, observations and attachments."""

from __future__ import annotations

import difflib
import re
import unicodedata
from datetime import date
from typing import NamedTuple

from ...errors import BusinessException, Divergence, ScreenError
from ...observability import runlog
from . import forms, save_dialog, vision
from .follow_up import _type_date
from .forms import Entry
from .screen import RemoteScreen
from .vision import Box, normalize


_WINDOW = "Notas Fiscais de medição"


def _module(boxes) -> bool:
    return forms.has_tab(boxes, "CONTRATOS") and forms.has_tab(boxes, "DOCUMENTOS")


def note_window(boxes) -> Box | None:
    return forms.window_title(boxes, _WINDOW)


def _show_documents_tab(screen: RemoteScreen) -> None:
    """The filtered-contracts tab may appear late and push DOCUMENTOS to the right."""
    forms.click_label(screen, "DOCUMENTOS", area=forms.TOP, where=forms.is_tab, target="aba_documentos")
    try:
        forms.wait_label(screen, "Dt. Emissão", timeout=20, area=forms.TOP)
    except ScreenError:
        forms.click_label(screen, "DOCUMENTOS", area=forms.TOP, where=forms.is_tab, target="aba_documentos")
        forms.wait_label(screen, "Dt. Emissão", area=forms.TOP)


def check_documents(screen: RemoteScreen, entry: Entry) -> None:
    forms.open_module(screen, "Documentos", _module)
    forms.select_contract(screen, entry.contrato)
    _show_documents_tab(screen)


# --- new document -----------------------------------------------------------


def _pick_measurement(screen: RemoteScreen, entry: Entry) -> None:
    label = forms.wait_label(screen, "Cód. Medição")
    code = forms.region_around(label.x + 110, label.y, 40, 60)
    if forms.shows(screen.capture(), code, entry.medicao):
        return
    screen.click(label.x + 191, label.y - 1)  # three dots
    button = forms.wait_label(screen, "Selecionar", timeout=60)
    image = screen.wait_stable()

    def listed():
        boxes = forms.read(image)
        y = forms.row_y(boxes, 0, entry.medicao)
        return boxes, y, "" if y is None else forms.row_text(boxes, y)

    def matching():
        found = listed()
        return found if forms.money(entry.amount) in found[2] else None

    boxes, y, row = vision.confirm(matching) or listed()
    if y is None:
        raise BusinessException(f"a medição {entry.medicao} não aparece na lista do documento")
    if forms.money(entry.amount) not in row and not forms.waived(entry, "valor_lista"):
        screen.save_failure("divergencia-valor-lista")
        raise Divergence(
            "valor_lista", f"valor diferente na lista de medições: {row}",
            campo="valor na lista de medições", esperado=forms.money(entry.amount), lido=row, fix="amount",
        )
    column = forms.find(boxes, "Fornecedor", lambda b: b.y < y)
    screen.click(column.x if column else button.x - 500, y)
    screen.click_box(button)
    forms.gone(screen, "Selecionar")
    if not forms.shows(screen.wait_stable(), code, entry.medicao):
        raise ScreenError("A medição escolhida não apareceu no documento.")


_DUPLICATE = ("jaexiste", "jacadastrad", "jalancad", "duplicad")


def duplicate_warning(boxes) -> bool:
    text = normalize(" ".join(box.text for box in sorted(boxes, key=lambda b: (b.y, b.x))))
    return any(word in text for word in _DUPLICATE)


def _dismiss_duplicate(screen: RemoteScreen) -> bool:
    """Close the warning that the number already exists; True when there was one."""
    image = screen.wait_stable(settle_seconds=0.5)
    boxes = forms.look(image, lambda b: b if duplicate_warning(b) else None)
    if boxes is None:
        return False
    if forms.question(boxes) is not None:
        raise ScreenError("O aviso de nota existente faz uma pergunta; responda no navegador e use r.")
    ok = forms.find(boxes, "OK")
    if ok is None:
        screen.press("Enter")
    else:
        screen.click_box(ok)
    screen.wait_stable()
    return True


def _choose_series(screen: RemoteScreen, entry: Entry) -> None:
    box = forms.wait_label(screen, "Série")
    x, y = forms.left(box) + 106, box.y - 4
    forms.choose(screen, x, y, entry.series, forms.region_around(x, y, 25, 50), "Série")


def _type_condition(screen: RemoteScreen, x: int, y: int) -> None:
    """Empty the field, click it again and type "À V": Mega completes "À VISTA".

    Nothing else is tried, because other ways of picking it can choose another condition.
    """
    region = forms.region_around(x, y, 66, 60)
    if forms.shows(screen.capture(), region, "À VISTA"):
        return

    def alt_code() -> None:  # Windows code of "À": Alt+0192 on the numeric keypad
        runlog.event("teclado:alt_codigo", codigo="0192")
        screen.page.keyboard.down("Alt")
        for digit in "0192":
            screen.press(f"Numpad{digit}")
        screen.page.keyboard.up("Alt")

    # Alt+0192 is the way that worked in the field; the plain key event reaches the canvas as nothing.
    for accented in (alt_code, lambda: screen.type_text("À")):
        screen.click(x, y)
        screen.pause(0.1)
        screen.press("End")
        screen.press("Shift+Home")
        screen.press("Delete")
        screen.pause(0.2)
        accented()
        for char in " V":
            screen.pause(0.1)
            screen.type_text(char)
        screen.pause(0.3)
        screen.press("Tab")
        if forms.shows(screen.wait_stable(settle_seconds=0.6), region, "À VISTA"):
            return
    raise ScreenError("A condição de pagamento não ficou em 'À VISTA'.")


# Document fields, 1360x768 (centre of each value): clicked once, then Tab walks the order
# Nr. Documento > Chave NF-e > Tipo Fiscal > Série > Tipo Financeiro > Dt. Entrada >
# Dt. Emissão > Cond. Pagto > Dt. Competência.
_DOC_FIELDS = {
    "number": (369, 363),
    "fiscal": (416, 387),
    "series": (600, 387),
    "financial": (1044, 386),
    "entered": (615, 441),
    "issued": (1024, 441),
    "condition": (400, 469),
    "competence": (1020, 468),
}


def _a_vista(screen: RemoteScreen) -> None:
    """Type "À V" in the focused field: Mega completes "À VISTA"."""
    runlog.event("teclado:alt_codigo", codigo="0192")
    screen.page.keyboard.down("Alt")
    for digit in "0192":
        screen.press(f"Numpad{digit}")
    screen.page.keyboard.up("Alt")
    for char in " V":
        screen.pause(0.1)
        screen.type_text(char)
    screen.pause(0.2)


def _document_filled(screen: RemoteScreen, entry: Entry) -> bool:
    """One capture, every field read: True when the whole document block is right."""
    image = screen.capture()
    today = date.today()
    wanted = (
        ("number", entry.number, True),
        ("fiscal", "NFES", False),
        ("series", entry.series, True),
        ("financial", "NFES", False),
        ("entered", f"{entry.issued_on:%d/%m/%Y}", False),
        ("issued", f"{entry.issued_on:%d/%m/%Y}", False),
        ("condition", "À VISTA", False),
        ("competence", f"{today:%d/%m/%Y}", False),
    )
    wrong = []
    for name, text, whole in wanted:
        x, y = _DOC_FIELDS[name]
        before, after = (20, 120) if name == "number" else (70, 70)
        if not forms.shows(image, forms.region_around(x, y, before, after), text, whole=whole):
            wrong.append(name)
    runlog.event("documento:conferencia", erradas=wrong)
    return not wrong


def _fill_document(screen: RemoteScreen, entry: Entry) -> None:
    """Fill the document block with Tab; the click-by-click way stays as the fallback."""
    screen.wait_stable(settle_seconds=0.3)
    screen.go("nota_nr_documento", lambda: _DOC_FIELDS["number"])
    screen.press("Control+a")
    screen.type_text(entry.number)
    screen.press("Tab")  # to Chave NF-e
    if _dismiss_duplicate(screen):
        entry.series = "-"
        return _fill_document_by_click(screen, entry)
    screen.press("Tab")  # to Tipo Doc. (Fiscal)
    screen.type_text("NFES")
    screen.press("Tab")  # to Série
    if entry.series not in ("UN", ""):
        screen.type_text(entry.series)
    screen.press("Tab")  # to Tipo Doc. (Financeiro)
    screen.type_text("NFES")
    screen.press("Tab")  # to Dt. Entrada
    for value in (entry.issued_on, entry.issued_on):  # Dt. Entrada, Dt. Emissão
        screen.press("Control+a")
        screen.type_text(f"{value:%d%m%Y}")
        screen.press("Tab")
    screen.press("Control+a")  # Cond. Pagto
    _a_vista(screen)
    screen.press("Tab")  # to Dt. Competência
    screen.press("Control+a")
    screen.type_text(f"{date.today():%d%m%Y}")
    screen.press("Tab")
    screen.wait_stable(settle_seconds=0.3)
    if _document_filled(screen, entry):
        if entry.series != "-" and _dismiss_duplicate(screen):
            entry.series = "-"
            _choose_series(screen, entry)
        return
    runlog.warn("documento:tab_falhou", motivo="campos não ficaram como esperado; refazendo por clique")
    _fill_document_by_click(screen, entry)


def _fill_document_by_click(screen: RemoteScreen, entry: Entry) -> None:
    def field(label: str, dx: int, dy: int) -> tuple[int, int]:
        # From the left edge: the OCR may join a label with the value beside it.
        box = forms.wait_label(screen, label)
        return forms.left(box) + dx, box.y + dy

    x, y = field("Nr. Documento", 134, -5)
    forms.fill(screen, x, y, entry.number, forms.region_around(x, y, 20, 120), "Nr. Documento")
    if _dismiss_duplicate(screen):
        entry.series = "-"
    for label, dx in (("Tipo Doc. (Fiscal)", 183), ("Tipo Doc. (Financeiro)", 192)):
        x, y = field(label, dx, -3)
        forms.choose(screen, x, y, "NFES", forms.region_around(x, y, 62, 50), label)
    _choose_series(screen, entry)
    for label, name, dx, value in (
        ("Dt. Entrada", "data_entrada", 116, entry.issued_on),
        ("Dt. Emissão", "data_emissao", 173, entry.issued_on),
        ("Dt. Competência", "data_competencia", 170, date.today()),
    ):
        _type_date(screen, name, *field(label, dx, -3), value)
    x, y = field("Cond.Pagto.", 166, -2)
    _type_condition(screen, x, y)
    if entry.series != "-" and _dismiss_duplicate(screen):
        entry.series = "-"
        _choose_series(screen, entry)


def insert_note(screen: RemoteScreen, entry: Entry) -> None:
    if forms.look(screen.capture(), note_window) is None:
        screen.press("Alt+i")  # Inserir
    title = forms.wait(screen, note_window, "janela da nota")
    forms.check_spe(screen, title, entry)
    forms.click_label(screen, "DOCUMENTO", target="aba_documento")
    _pick_measurement(screen, entry)
    _fill_document(screen, entry)


def _total(screen: RemoteScreen, label: Box, wanted: str) -> str:
    image = screen.capture()
    region = forms.region_around(label.x + 110, label.y, 55, 55)

    def exact():
        text = forms.line_at(image, region)
        return text if forms.digits(text) == wanted else None

    return vision.confirm(exact) or forms.line_at(image, region)


def appropriation(boxes) -> Box | None:
    """The "Sim" of "Deseja apropriar todos os itens automaticamente?"."""
    asked = forms.question(boxes)
    if asked is None or "apropriar" not in normalize(asked[2]):
        return None
    return asked[0]


def receive_items(screen: RemoteScreen, entry: Entry) -> None:
    wanted = forms.digits(forms.money(entry.amount))
    yes = forms.look(screen.capture(), appropriation)  # a new try may find it open
    if yes is None:
        forms.click_label(screen, "ITENS MEDIÇÃO", target="aba_itens")
        label = forms.wait_label(screen, "Valor Total Nota")
        if forms.digits(_total(screen, label, wanted)) != wanted:
            forms.click_label(screen, "Receber todos", target="receber_todos")
            region = forms.region_around(label.x + 110, label.y, 55, 55)

            def answered(image):
                # Mega asks only sometimes: with a single item it appropriates by itself.
                asked = forms.look(image, appropriation)
                if asked is not None:
                    return asked
                return True if forms.digits(forms.line_at(image, region)) == wanted else None

            outcome = screen.wait_for(answered, "pergunta ou total dos itens", timeout_seconds=10)
            yes = None if outcome is True else outcome
    if yes is not None:
        screen.click_box(yes)
    screen.wait_stable(settle_seconds=0.5)
    label = forms.wait_label(screen, "Valor Total Nota")
    screen.poll(
        lambda image: True if forms.digits(_total(screen, label, wanted)) == wanted else None,
        timeout_seconds=20,
    )
    total = _total(screen, label, wanted)
    if forms.digits(total) != wanted and not forms.waived(entry, "total_nota"):
        screen.save_failure("divergencia-total-nota")
        raise Divergence(
            "total_nota", f"o total da nota é '{total}', esperado {forms.money(entry.amount)}; lançar à mão",
            campo="total da nota", esperado=forms.money(entry.amount), lido=total,
        )


def cancel_note(screen: RemoteScreen) -> None:
    """Leave the rehearsal without saving; a question on screen is left for the operator."""
    def cancel(boxes):
        anchor = forms.find(boxes, "Valor Total Nota")
        return anchor and forms.button_below(boxes, "Cancelar", anchor)

    button = forms.look(screen.capture(), cancel)
    if button is None:
        raise ScreenError("Não encontrei o Cancelar; cancele a nota no navegador.")
    screen.click_box(button)
    screen.wait_stable()


_APPROPRIATION = "Apropriação de Movimentos"


def appropriation_confirm(boxes) -> Box | None:
    """Confirmar of "Apropriação de Movimentos", the window Mega opens after saving the note.

    Its buttons are Confirmar and Fechar (not Cancelar), so button_below does not fit.
    """
    title = forms.window_title(boxes, _APPROPRIATION)
    if title is None:
        return None
    for button in forms.find_all(boxes, "Confirmar", lambda b: b.y > title.y):
        if forms.find(boxes, "Fechar", lambda b: abs(b.y - button.y) <= 8 and b.x > button.x):
            return button
    return None


def confirm_appropriation(screen: RemoteScreen, image=None, *, wait_seconds: float = 3) -> bool:
    """Confirm the appropriation window when it shows up; True when there was one."""
    def seen(shot):
        return appropriation_confirm(forms.read(shot))

    button = seen(image) if image is not None else None
    if button is None:
        button = screen.poll(seen, timeout_seconds=wait_seconds)
    if button is None:
        return False
    runlog.event("apropriacao:confirmar", x=button.x, y=button.y)
    screen.click_box(button)
    forms.wait_closed(
        screen, lambda boxes: forms.window_title(boxes, _APPROPRIATION), "fechamento da Apropriação"
    )
    return True


def save_note(screen: RemoteScreen, entry: Entry, before_click) -> None:
    """First write: Confirmar saves the document and the window stays open."""
    anchor = forms.wait_label(screen, "Valor Total Nota")
    button = forms.wait(
        screen, lambda b: forms.button_below(b, "Confirmar", anchor), "botão Confirmar"
    )
    before = screen.capture()
    before_click()
    screen.click_box(button)
    after = screen.wait_stable(settle_seconds=0.5, timeout_seconds=90)
    if confirm_appropriation(screen, after):
        after = screen.wait_stable()
    if entry.series != "-" and _dismiss_duplicate(screen):
        # Mega refused the save, so confirming once more does not repeat a write.
        entry.series = "-"
        forms.click_label(screen, "DOCUMENTO", target="aba_documento")
        _choose_series(screen, entry)
        forms.click_label(screen, "ITENS MEDIÇÃO", target="aba_itens")
        anchor = forms.wait_label(screen, "Valor Total Nota")
        screen.click_box(
            forms.wait(screen, lambda b: forms.button_below(b, "Confirmar", anchor), "botão Confirmar")
        )
        after = screen.wait_stable(settle_seconds=0.5, timeout_seconds=90)
    if before.shape == after.shape and (before == after).all():
        raise ScreenError(
            "O Confirmar da nota não mudou a tela. Confira se gravou; se não, confirme à mão antes do r."
        )


def _question_buttons(boxes) -> bool:
    """Sim and Não side by side: a Mega question. Grid cells in other rows do not count."""
    for yes in forms.find_all(boxes, "Sim"):
        if forms.find(boxes, "Não", lambda b: abs(b.y - yes.y) <= 8 and 0 < abs(b.x - yes.x) <= 250):
            return True
    return False


def note_saved(screen: RemoteScreen, entry: Entry) -> None:
    image = screen.wait_stable()
    if confirm_appropriation(screen, image, wait_seconds=0):  # a resume may find it open
        image = screen.wait_stable()
    message = forms.look(image, forms.error_message)
    if message:
        raise ScreenError(f"O Mega mostrou um erro: {message}")
    if forms.look(image, _question_buttons):
        raise ScreenError("Há uma pergunta na tela depois do Confirmar; responda e use r.")
    if not forms.look(image, lambda b: note_window(b) and forms.find(b, "OBSERVAÇÕES")):
        raise ScreenError("Não vejo a nota aberta com a aba Observações depois do Confirmar.")


# --- observations and attachments ------------------------------------------


def pasted_tokens(text: str, limit: int = 8) -> list[str]:
    """Words of the justification that survive OCR: ASCII letters/digits only, 4+ chars.

    The en dash, accents and the like make the OCR disagree with the clipboard, so the
    check looks at plain words spread over the whole text, never at its first characters.
    """
    seen: list[str] = []
    for word in re.findall(r"[A-Za-z0-9]{4,}", unicodedata.normalize("NFKD", text)):
        token = normalize(word)
        if token not in seen:
            seen.append(token)
    if len(seen) <= limit:
        return seen
    step = len(seen) / limit
    return [seen[int(i * step)] for i in range(limit)]


def text_pasted(seen_text: str, tokens: list[str]) -> bool:
    """At least half of the tokens (and two of them) are in the OCR text."""
    if not tokens:
        return False
    found = sum(1 for token in tokens if token in normalize(seen_text))
    return found >= max(2, (len(tokens) + 1) // 2)


def write_observations(screen: RemoteScreen, entry: Entry) -> None:
    """Paste the justification. Never type it: accents lose keys in the remote canvas."""
    screen.press("Alt+b")  # OBSERVAÇÕES
    label = forms.wait_label(screen, "Obs. Financeira")
    start = forms.left(label)
    area = (start - 10, label.y + 10, start + 900, label.y + 230)
    text = entry.clipboard or "\n".join(entry.justification)
    tokens = pasted_tokens(text)
    if entry.clipboard:
        screen.page.evaluate("text => navigator.clipboard.writeText(text)", entry.clipboard)
    # Without a clipboard of its own, the remote one still holds the copy made when reading it.
    for _ in range(2):
        screen.click(start + 200, label.y + 60)
        screen.press("Control+a")
        screen.press("Control+v")
        image = screen.wait_stable(settle_seconds=0.5)
        if vision.confirm(
            lambda: text_pasted(" ".join(box.text for box in vision.read_region(image, area)), tokens)
        ):
            return
    # A step that types over a screen it did not check corrupts the note: stop, no retry.
    raise BusinessException(
        "Não confirmei a justificativa colada em Obs. Financeira. Confira a nota no Mega à mão; "
        "o robô não digita esse texto."
    )


def _attachment_window(boxes) -> Box | None:
    return forms.find(boxes, "Origem anexo")


class AttachmentRow(NamedTuple):
    y: int
    description: str  # normalized
    filename: str  # normalized


def _slice(box: Box, low: float, high: float) -> str:
    """The part of an OCR box lying between two x positions, by even character spacing.

    The OCR often joins the clipped "Origem anexo" text with the description beside it
    ("Notas Fiscais - Contrato de Empreiteirc nf"); cutting by column keeps only the cell.
    """
    if not box.text:
        return ""
    start = box.x - box.width / 2
    step = box.width / len(box.text)
    return "".join(c for i, c in enumerate(box.text) if low <= start + (i + 0.5) * step < high)


def attachment_rows(boxes, header: Box, column: Box, file_column: Box | None) -> list[AttachmentRow]:
    """Rows of the attachment grid with the Descrição and Nome arquivo cells cut by column."""
    low = forms.left(column) - 3
    high = forms.left(file_column) - 3 if file_column is not None else low + 255
    band = sorted((b for b in boxes if header.y + 8 < b.y < header.y + 130), key=lambda b: b.y)
    groups: list[list[Box]] = []
    for box in band:
        if groups and abs(box.y - groups[-1][0].y) <= 7:
            groups[-1].append(box)
        else:
            groups.append([box])
    rows = []
    for group in groups:
        group.sort(key=forms.left)
        description = normalize(" ".join(_slice(b, low, high) for b in group))
        filename = normalize(" ".join(_slice(b, high, 10**6) for b in group))
        # A row whose cells the OCR could not read is still a row: it may be the one just inserted.
        rows.append(AttachmentRow(round(sum(b.y for b in group) / len(group)), description, filename))
    return rows


def has_description(rows, description: str) -> bool:
    wanted = normalize(description)
    return any(
        row.description.endswith(wanted) and len(row.description) - len(wanted) <= 2 for row in rows
    )


def _same_file(seen: str, name: str) -> bool:
    return difflib.SequenceMatcher(None, seen, normalize(name)).ratio() >= 0.85


def row_to_describe(rows, name: str) -> AttachmentRow | None:
    """The row still without description, which Mega blocks further inserts on.

    A retry must describe it instead of inserting again; the one of this file wins when
    there are several, otherwise the lowest (the newest).
    """
    open_rows = [row for row in rows if not row.description]
    named = [row for row in open_rows if _same_file(row.filename, name)]
    pool = named or open_rows
    return pool[-1] if pool else None


def wildcard_name(name: str) -> str:
    """The file name with "?" for each non-ASCII letter: typing "á" in the remote canvas loses keys."""
    return "".join(c if c.isascii() else "?" for c in name)


def _open_attachments(screen: RemoteScreen) -> None:
    """The Anexos button sits at the bottom of the note, which may need scrolling."""
    title = forms.wait(screen, note_window, "janela da nota")
    screen.click_box(forms.reveal(screen, "Anexos", title.x, title.y + 250))
    screen.wait_stable()
    _answer_save_question(screen)


def _answer_save_question(screen: RemoteScreen) -> None:
    """Mega may ask to save the note before attaching: the answer is always Sim."""

    def save_question(boxes):
        asked = forms.question(boxes)
        if asked is not None and any(w in normalize(asked[2]) for w in ("grav", "salv")):
            return asked[0]
        return None

    yes = forms.look(screen.capture(), save_question)
    if yes is not None:
        runlog.event("anexos:pergunta_gravar", resposta="Sim")
        screen.click_box(yes)
        screen.wait_stable()


# Attachment grid, 1360x768: first row centre, row step and the Descrição cell column.
_ROW_FIRST_Y, _ROW_STEP, _DESC_X = 283, 19, 559


def row_y(index: int) -> int:
    return _ROW_FIRST_Y + _ROW_STEP * index


def row_has_ink(image, y: int, *, left: int = 310, right: int = 1050, half: int = 7) -> bool:
    """Whether the grid row at `y` holds a record: text or a selection colour, not white."""
    strip = image[max(0, y - half) : y + half + 1, left:right]
    if strip.size == 0:
        return False
    gray = strip.mean(axis=2) if strip.ndim == 3 else strip
    return float((gray < 170).mean()) > 0.004 or float((gray < 240).mean()) > 0.5


def count_rows(image, limit: int = 12) -> int:
    """Rows already in the attachment grid, counted by pixels from the first row down."""
    count = 0
    while count < limit and row_has_ink(image, row_y(count)):
        count += 1
    return count


def _grid(screen: RemoteScreen, expected=()) -> tuple[Box, Box, list[AttachmentRow]]:
    """The attachment grid; the careful engine reads when an `expected` description is missing."""
    header = forms.wait(screen, _attachment_window, "janela de Anexos")
    image = screen.wait_stable()

    def grid():
        boxes = forms.read(image)
        column = forms.find(boxes, "Descrição", lambda b: abs(b.y - header.y) <= 8)
        if column is None:
            return None
        files = forms.find(boxes, "Nome arquivo", lambda b: abs(b.y - header.y) <= 8)
        if forms.has(boxes, "Nenhum Registro"):  # empty grid: its placeholder is not a row
            return header, column, []
        found_rows = attachment_rows(boxes, header, column, files)
        return header, column, [row for row in found_rows if row_has_ink(image, row.y)]

    def complete():
        found = grid()
        return found if found and all(has_description(found[2], text) for text in expected) else None

    found = vision.confirm(complete) or grid()
    if found is None:
        raise ScreenError("Não reconheci a janela de Anexos.")
    return found


# First row of the file list of "Abrir", from the title position returned by _open_dialog.
_FIRST_FILE = (245, 123)


def _open_dialog(screen: RemoteScreen) -> Box:
    """Where the title of the "Abrir" dialog would be for the Salvar como offsets."""
    button = forms.wait_label(screen, "Nova pasta", timeout=30)
    return Box("Abrir", button.x - 76, button.y - 65, 0, 0)


def _pick_file(screen: RemoteScreen, entry: Entry, name: str) -> None:
    title = save_dialog.open_folder(screen, entry.medicao, locate=_open_dialog, create=False)
    label = forms.wait_label(screen, "Nome:")
    screen.click(label.x + 150, label.y)
    screen.press("Control+a")
    screen.type_text(wildcard_name(name))
    screen.press("Enter")
    if not name.isascii():
        # Enter on a pattern only filters the list; open the single file left in it.
        screen.wait_stable(settle_seconds=0.3)
        screen.click(title.x + _FIRST_FILE[0], title.y + _FIRST_FILE[1])
        screen.press("Enter")
    forms.gone(screen, "Nova pasta")


def _dismiss_attachment_error(screen: RemoteScreen) -> None:
    """Close the Mega errors a failed try leaves over the grid (missing Descrição, file not found)."""
    boxes = forms.read(screen.capture())
    message = forms.error_message(boxes)
    if not message or not any(word in normalize(message) for word in ("obrigatorio", "abrirdoarquivo", "abriroarquivo")):
        return
    runlog.event("anexos:fechar_erro", mensagem=message)
    ok = forms.find(boxes, "OK")
    if ok is None:
        screen.press("Enter")
    else:
        screen.click_box(ok)
    screen.wait_stable()


def attach_files(screen: RemoteScreen, entry: Entry, before_click) -> None:
    """Second write: add the invoice and the slip, then Confirmar the attachment window."""
    _dismiss_attachment_error(screen)
    if forms.look(screen.capture(), _attachment_window) is None:
        _open_attachments(screen)
    _header, _column, rows = _grid(screen, [description for _name, description in entry.files])
    for name, description in entry.files:
        if has_description(rows, description):
            continue
        # A retry finds the row inserted before: describe it, never insert the file twice.
        target = row_to_describe(rows, name)
        if target is not None:
            y = target.y
        else:
            y = row_y(count_rows(screen.capture()))
            screen.press("Alt+i")  # Inserir comes first: nothing is described before the row exists
            _pick_file(screen, entry, name)
            if screen.poll(lambda image: True if row_has_ink(image, y) else None, timeout_seconds=15) is None:
                raise BusinessException(
                    f"O anexo '{name}' não apareceu na grade depois de Inserir; confira a janela de Anexos."
                )
            rows.append(AttachmentRow(y, "", normalize(name)))
        screen.click(_DESC_X, y, target="anexo_descricao", source="mapa")
        screen.type_text(description)
        screen.press("Tab")
        forms.stop_on_error(screen.capture())  # Mega refuses with "Descrição" when it did not take
        rows[[row.y for row in rows].index(y)] = AttachmentRow(y, normalize(description), normalize(name))
    # The grid is read once more before Confirmar: this is the check, so Anexos opens only once.
    expected = [text for _name, text in entry.files]
    header, _column, final_rows = _grid(screen, expected)
    missing = [text for text in expected if not has_description(final_rows, text)]
    if missing:
        raise ScreenError(f"Anexos sem descrição na grade: {', '.join(missing)}.")
    entry.attachments_verified = True
    button = forms.wait(
        screen, lambda b: forms.button_below(b, "Confirmar", header), "Confirmar dos anexos"
    )
    before_click()
    screen.click_box(button)

    def answered(boxes):
        asked = forms.question(boxes)
        if asked is not None and "grava" in normalize(asked[2]):
            return asked[0]
        return None

    def closed_or_asked(image):
        forms.stop_on_error(image)
        asked = forms.look(image, answered)
        if asked is not None:
            return asked
        return "fechou" if forms.look(image, _attachment_window) is None else None

    result = screen.wait_for(closed_or_asked, "fechamento de Anexos", timeout_seconds=90)
    if result != "fechou":  # "Grava as alterações efetuadas?"
        screen.click_box(result)
        forms.gone(screen, "Origem anexo", timeout=90)


def files_attached(screen: RemoteScreen, entry: Entry) -> None:
    """Check the attachments; reopens them only when this run did not verify the grid itself."""
    if getattr(entry, "attachments_verified", False):
        if forms.look(screen.capture(), _attachment_window) is not None:
            raise ScreenError("A janela de Anexos continua aberta depois de Confirmar.")
        return
    if forms.look(screen.capture(), _attachment_window) is not None:
        # Rows in a window that is still open are not saved yet.
        raise ScreenError("A janela de Anexos continua aberta; confirme à mão antes do r.")
    _open_attachments(screen)
    header, _column, rows = _grid(screen, [text for _name, text in entry.files])
    missing = [text for _name, text in entry.files if not has_description(rows, text)]
    if missing:
        raise ScreenError(f"Anexos não gravados: {', '.join(missing)}.")
    button = forms.look(screen.capture(), lambda b: forms.button_below(b, "Cancelar", header))
    if button is None:
        raise ScreenError("Não encontrei o Cancelar da janela de Anexos.")
    screen.click_box(button)
    forms.gone(screen, "Origem anexo")
