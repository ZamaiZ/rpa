"""Gerar CPAG/TRF: instalment, payment data, "Sim" and what Mega answers."""

from __future__ import annotations

import re
from difflib import SequenceMatcher

import cv2

from ...documents.boleto import barcode_from_line
from ...observability import runlog
from ...errors import AccountMissing, ScreenError
from . import forms, invoices, vision
from .follow_up import _type_date
from .forms import Entry
from .screen import RemoteScreen
from .vision import normalize


HIERARCHY = "bloqueado_hierarquia"

# Typed line groups: horizontal offset from the centre of the "Linha Digitável" label.
# Centres of the 8 fields of "Linha Digitável" from the centre of its label (1360x768 prints:
# 264, 325, 397, 460, 534, 598, 650, 722 with the label at 278), and the digits each takes.
_LINE_FIELDS = ((-14, 0, 5), (47, 5, 10), (119, 10, 15), (182, 15, 21),
                (256, 21, 26), (320, 26, 32), (372, 32, 33), (444, 33, 47))

# Bank names as written in invoices, to their national code. Longer names first.
_BANK_CODES = (
    ("nubank", "260"), ("nupagamentos", "260"), ("itau", "341"), ("bradesco", "237"),
    ("santander", "33"), ("caixa", "104"), ("brasil", "1"), ("inter", "77"),
    ("sicoob", "756"), ("bancoob", "756"), ("sicredi", "748"), ("btg", "208"),
    ("c6", "336"), ("safra", "422"), ("banrisul", "41"), ("original", "212"),
    ("mercadopago", "323"), ("pagseguro", "290"), ("pagbank", "290"), ("stone", "197"),
    ("cora", "403"),
)


def _export_window(boxes):
    return forms.find(boxes, "Gerar Parcelas")


def open_export(screen: RemoteScreen, entry: Entry) -> None:
    if forms.look(screen.capture(), _export_window) is None:
        forms.wait(screen, invoices.note_window, "janela da nota")
        screen.press("Alt+e")  # Gerar CPAG/TRF
    forms.wait(screen, _export_window, "janela Exportar Nota Fiscal", timeout=90)


def instalment(screen: RemoteScreen, entry: Entry) -> None:
    """One instalment for the full amount, due on the chosen date."""
    image = screen.capture()
    if forms.look(image, lambda b: forms.find(b, "Dia da Semana")) is None:
        if forms.look(image, lambda b: forms.find(b, "Cobrança")):
            return  # already generated
        forms.click_label(screen, "Gerar Parcelas", target="gerar_parcelas")
    week = forms.wait_label(screen, "Dia da Semana")
    due = f"{entry.due:%d/%m/%Y}"

    def read_table() -> tuple[list, str]:
        image = screen.wait_stable(settle_seconds=0.8)

        def table():
            boxes = forms.read(image)
            rows = [b for b in boxes if week.y + 30 < b.y < week.y + 160]
            return boxes, " ".join(b.text for b in sorted(rows, key=lambda b: (b.y, b.x)))

        def expected():
            found = table()
            return found if due in found[1] and forms.money(entry.amount) in found[1] else None

        return vision.confirm(expected) or table()

    boxes, table = read_table()
    # The date field cuts its first digit on screen, so the row below is what is checked.
    for clear in (False, True):
        if due in table:
            break
        screen.click(week.x - 102, week.y + 18)
        screen.pause(0.4)
        if clear:
            screen.press("End")
            screen.press("Shift+Home")
            screen.press("Delete")
        screen.press("Home")
        screen.type_text(f"{entry.due:%d%m%Y}")
        screen.press("Tab")
        boxes, table = read_table()
    if forms.money(entry.amount) not in table or due not in table:
        raise ScreenError(f"A parcela não confere com {forms.money(entry.amount)} em {entry.due:%d/%m/%Y}: {table}")
    if len(re.findall(r"\d{2}/\d{2}/\d{4}", table)) != 1:
        raise ScreenError("Há mais de uma parcela; esperava só uma.")
    button = forms.button_below(boxes, "Confirmar", week)
    if button is None:
        raise ScreenError("Não encontrei o Confirmar das parcelas.")
    screen.click_box(button)
    forms.gone(screen, "Dia da Semana")


def _charge_tab(screen: RemoteScreen) -> None:
    if forms.look(screen.capture(), lambda b: forms.find(b, "Cobrança")) is None:
        forms.click_label(screen, "EDIÇÃO", target="aba_edicao")
    forms.click_label(screen, "Cobrança", target="aba_cobranca")


def _electronic(screen: RemoteScreen) -> None:
    label = forms.wait(
        screen,
        lambda boxes: next((b for b in boxes if normalize(b.text).startswith("formad")), None),
        "campo Forma de Pagamento",
    )
    x, y = forms.left(label) + 40, label.y + 18
    region = forms.region_around(forms.left(label), y, 4, 190)
    forms.choose(screen, x, y, "Pagamento Eletr", region, "Forma de Pagamento")


def barcode_readings(image, label, expected: str = "") -> list[str]:
    """Digits under "Código de Barras", read in more than one way.

    The OCR can swallow one of a long run of zeros; a wrong value never turns into
    exactly the expected 44 digits, so any reading that equals them is accepted.
    """
    start = forms.left(label)
    crop = image[label.y + 8 : label.y + 25, start - 4 : start + 345]
    area = (start - 4, label.y + 8, start + 345, label.y + 25)
    readings = [forms.digits(vision.read_line(image, area))]
    if readings[0] == expected:
        return readings
    for scale in (2, 3, 1):
        big = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        padded = cv2.copyMakeBorder(big, 20, 20, 20, 20, cv2.BORDER_CONSTANT, value=(255, 255, 255))
        boxes = sorted(vision.read_text(padded), key=lambda b: b.x)
        readings.append(forms.digits("".join(b.text for b in boxes)))
    return readings


def _slip(screen: RemoteScreen, entry: Entry) -> None:
    forms.click_label(screen, "Boleto", target="forma_boleto")
    label = forms.wait_label(screen, "Linha Digitável")
    for number, (_offset, start, end) in enumerate(_LINE_FIELDS, 1):
        screen.go(f"linha_{number}")  # fixed field centres, y 379
        screen.press("Home")
        screen.type_text(entry.line[start:end])
    screen.press("Tab")
    image = screen.wait_stable(settle_seconds=0.5)
    barcode = forms.wait_label(screen, "Código de Barras")
    expected = barcode_from_line(entry.line)
    readings = barcode_readings(image, barcode, expected)
    if expected not in readings:
        raise ScreenError(f"O código de barras da tela ({readings[-1]}) não confere com o boleto.")


def bank_code(name: str) -> str:
    """National code of a bank name or number; empty when unknown."""
    flat = normalize(name)
    number = re.match(r"\d{1,3}", flat)
    if number:
        return number.group().lstrip("0")
    return next((code for key, code in _BANK_CODES if key in flat), "")


def _same_number(registered: str, written: str) -> bool:
    return forms.digits(registered).lstrip("0") == forms.digits(written).lstrip("0")


def account_matches(cells: dict[str, str], bank, supplier: str) -> bool:
    """Whether a row of "Contas do Agente" is the invoice account of this supplier."""
    code, registered = bank_code(bank.bank), forms.digits(cells["banco"]).lstrip("0")
    if code:
        same_bank = registered == code
    else:
        written, shown = normalize(bank.bank), normalize(cells["nome"])
        same_bank = bool(written and shown) and (written in shown or shown in written)
    agency = _same_number(cells["agencia"], bank.agency) or (
        # Mega shows "3074-" when the agency check digit is not registered.
        cells["agencia"].rstrip().endswith("-")
        and _same_number(cells["agencia"], bank.agency.split("-")[0])
    )
    ours, holder = normalize(supplier), normalize(cells["titular"])
    same_holder = bool(ours and holder) and (
        ours[:10] in holder or SequenceMatcher(None, ours, holder).ratio() >= 0.8
    )
    return same_bank and agency and _same_number(cells["conta"], bank.account) and same_holder


def _account_columns(boxes) -> tuple:
    """The title row of "Contas do Agente" and the left edge of each column."""
    header = forms.find(boxes, "Conta Corrente")
    if header is None:
        raise ScreenError("Não reconheci a janela de contas do fornecedor.")
    row = [b for b in boxes if abs(b.y - header.y) <= 8]
    edges = {}
    for key, label in (
        ("nome", "Nome do Banco"), ("banco", "Banco"), ("agencia", "Agência"),
        ("conta", "Conta Corrente"), ("titular", "Titular"),
    ):
        box = forms.find(row, label)
        if box is not None:
            edges[key] = forms.left(box) - 5
    # The OCR often joins the two short titles into "Banco Agência".
    joined = next((b for b in row if normalize(b.text) == "bancoagencia"), None)
    if joined is not None:
        edges["banco"] = forms.left(joined) - 5
        edges["agencia"] = forms.left(joined) + joined.width * 6 // 13 - 5
    if len(edges) != 5:
        raise ScreenError("Não reconheci as colunas das contas do fornecedor.")
    return header, edges


def account_rows(image, bank, supplier: str) -> list[tuple[int, int]]:
    """Clickable points of the registered rows equal to the invoice account.

    Each cell is read between its column titles, so neighbours never merge.
    """
    try:
        rows = _read_accounts(image, bank, supplier)
    except ScreenError:
        rows = []  # the fast engine did not make out the columns
    if rows:
        return rows
    with vision.accurate():
        return _read_accounts(image, bank, supplier)


def _read_accounts(image, bank, supplier: str) -> list[tuple[int, int]]:
    boxes = forms.read(image)
    header, edges = _account_columns(boxes)
    order = sorted(edges, key=edges.get)
    limits = dict(zip(order, [edges[key] for key in order[1:]] + [edges[order[-1]] + 290]))
    below = sorted(
        {b.y for b in boxes if header.y + 8 < b.y < header.y + 250 and edges["nome"] <= b.x}
    )
    found, last = [], None
    for y in below:
        if last is not None and y - last <= 7:
            continue
        last = y
        cells = {
            key: forms.line_at(image, (edges[key], y - 9, limits[key], y + 10)) for key in order
        }
        if account_matches(cells, bank, supplier):
            found.append((edges["nome"] + 25, y))
    return found


def _deposit(screen: RemoteScreen, entry: Entry) -> None:
    """Pick the registered account that is the same as the one on the invoice."""
    candidates = tuple(entry.banks) or ((entry.bank,) if entry.bank else ())
    if not candidates:
        raise AccountMissing("a nota não traz conta bancária")
    label = forms.wait_label(screen, "Depósito em Conta - Banco")
    x, y = forms.left(label), label.y + 18

    def matches(bank) -> bool:
        image = screen.wait_stable()
        return vision.confirm(lambda: shown(image, bank))

    def shown(image, bank) -> bool:
        boxes = forms.read(image)
        area = [b for b in boxes if label.y < b.y < label.y + 40 and x - 10 < b.x < x + 700]
        text = " ".join(b.text for b in sorted(area, key=lambda b: b.x))
        code = bank_code(bank.bank)
        named = normalize(bank.bank.split()[-1]) in normalize(text)
        return (named or bool(code) and code in forms.digits(text)) and forms.digits(
            bank.account
        ) in forms.digits(text)

    runlog.event("deposito:candidatos", contas=[f"{b.bank}|{b.agency}|{b.account}" for b in candidates])
    if any(matches(bank) for bank in candidates):
        runlog.event("deposito:ja_correto")
        return
    screen.click(x + 46, y)  # three dots
    button = forms.wait_label(screen, "Selecionar", timeout=60)
    image = screen.wait_stable()
    # One registered row for exactly one of the invoice accounts; anything else is not guessed.
    hits = [(bank, rows) for bank in candidates if (rows := account_rows(image, bank, entry.fornecedor))]
    if len(hits) != 1 or len(hits[0][1]) != 1:
        wanted = "; ".join(f"{b.bank}, ag. {b.agency}, conta {b.account}" for b in candidates)
        raise AccountMissing(
            f"não há uma única conta cadastrada igual à da nota ({wanted})"
            if not hits
            else f"mais de uma conta cadastrada confere com a nota ({wanted})"
        )
    bank, rows = hits[0]
    runlog.event("deposito:conta_escolhida", banco=bank.bank, conta=bank.account, linhas=rows)
    screen.click(*rows[0])
    screen.wait_stable()
    screen.click_box(button)
    forms.gone(screen, "Selecionar")
    if not matches(bank):
        raise ScreenError("O banco e a conta na tela não conferem com a nota.")


def payment_data(screen: RemoteScreen, entry: Entry) -> None:
    _charge_tab(screen)
    due = forms.wait_label(screen, "Vencimento")
    _type_date(screen, "data_vencimento", forms.left(due) + 36, due.y + 18, entry.due)
    _electronic(screen)
    if entry.line:
        _slip(screen, entry)
    else:
        _deposit(screen, entry)


def _question(boxes):
    """The "Sim" of the export question; its exact wording was never captured."""
    asked = forms.question(boxes)
    if asked is None or not re.search("confirm|export|grava", normalize(asked[2])):
        return None
    return asked[0]


def ask_export(screen: RemoteScreen, entry: Entry) -> None:
    """Confirmar only opens the question; nothing is exported before "Sim"."""
    def confirm_button(boxes):
        anchor = _export_window(boxes)
        return anchor and forms.button_below(boxes, "Confirmar", anchor)

    image = screen.capture()
    if forms.look(image, _question) is None:
        button = forms.look(image, confirm_button)
        if button is None:
            raise ScreenError("Não encontrei o Confirmar da exportação.")
        screen.click_box(button)
    forms.wait(screen, _question, "pergunta de exportação")
    with vision.accurate():  # the note number shown is checked below
        asked = forms.question(forms.read(screen.capture()))
    if asked is None:
        raise ScreenError("Não consegui reler a pergunta de exportação.")
    text = asked[2]
    numbers = [found.replace(".", "").lstrip("0") for found in re.findall(r"\d[\d.]*", text)]
    if numbers and entry.number.lstrip("0") not in numbers:
        raise ScreenError(f"A pergunta de exportação não é da nota {entry.number}: {text}")


def export(screen: RemoteScreen, entry: Entry, before_click) -> None:
    """Third write: "Sim"."""
    button = forms.wait(screen, _question, "pergunta de exportação")
    before_click()
    screen.click_box(button)
    screen.wait_for(
        lambda image: True if forms.look(image, _question) is None else None,
        "resposta do Mega",
        timeout_seconds=120,
    )


_AP_NUMBER = re.compile(
    r"\bA\.?P\.?\b\D{0,25}?(\d{3,7})\b[^\n]{0,20}?gerad|gerad\w*\D{0,25}?\bA\.?P\.?\D{0,10}(\d{3,7})",
    re.IGNORECASE,
)


def _answer(boxes) -> str | None:
    """What Mega answered to "Sim": hierarchy block, AP number, error or the appropriation window."""
    if forms.has(boxes, "Hierarquia Operacional"):
        return "hierarquia"
    if forms.error_message(boxes):
        return "erro"
    text = " ".join(b.text for b in sorted(boxes, key=lambda b: (b.y, b.x)))
    if _AP_NUMBER.search(text):
        return "ap"
    if invoices.appropriation_confirm(boxes) is not None:
        return "apropriacao"
    return None


def read_result(screen: RemoteScreen, entry: Entry) -> None:
    """Hierarchy block or AP number; any other answer is left on screen.

    Mega takes a while to answer "Sim", and the window stays unchanged meanwhile: wait for the
    answer itself, never for a still screen.
    """
    for _ in range(3):  # the appropriation window may come first
        screen.wait_for(lambda image: _answer(forms.read(image)), "resposta do Mega ao Sim", timeout_seconds=120)
        with vision.accurate():  # this answer is recorded as the outcome of the note
            image = screen.capture()
            boxes = forms.read(image)
        answer = _answer(boxes)
        if answer == "apropriacao":
            invoices.confirm_appropriation(screen, image)
            continue
        break
    if answer == "erro":
        raise ScreenError(f"O Mega mostrou um erro: {forms.error_message(boxes)}")
    if answer == "hierarquia":
        entry.outcome = HIERARCHY
        ok = forms.find(boxes, "OK")
        if ok is not None:
            screen.click_box(ok)
            screen.wait_stable()

            def cancel_button(shown):
                anchor = _export_window(shown)
                return anchor and forms.button_below(shown, "Cancelar", anchor)

            cancel = forms.look(screen.capture(), cancel_button)
            if cancel is not None:
                screen.click_box(cancel)
                screen.wait_stable()
        return
    number = _AP_NUMBER.search(" ".join(b.text for b in sorted(boxes, key=lambda b: (b.y, b.x))))
    if answer == "ap" and number:
        entry.outcome = f"ap_{number.group(1) or number.group(2)}"
        return
    raise ScreenError("Não reconheci a resposta do Mega ao Sim; confira a tela antes de qualquer coisa.")
