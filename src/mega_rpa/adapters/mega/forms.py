"""Shared pieces to operate Mega windows: find labels, fill and read back fields.

Positions are offsets from a label read by OCR, so a window may open anywhere.
Every filled field is read again; anything unexpected stops the run.
"""

from __future__ import annotations

import re
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from difflib import SequenceMatcher

import numpy as np

from ...errors import BusinessException, Divergence, ScreenError
from ...observability import runlog
from . import vision
from .screen import RemoteScreen
from .vision import Box, match_text, normalize


# Tabs, search bar, column titles and first rows of a module. Reading only this
# avoids the long lists below them, which take many seconds to recognise.
TOP = (0, 0, 4000, 240)

# Magnifier that opens the collapsed search bar; same place in every module.
MAGNIFIER = (80, 34)
# Tabs live above the grid header; anything lower is a column title or a cell.
TABS_BELOW = 88


@dataclass(slots=True)
class Entry:
    """Everything one launch needs, taken from the measurement and its files."""

    contrato: str
    medicao: str
    fornecedor: str
    amount: Decimal
    number: str
    issued_on: date
    provider_id: str
    customer_name: str
    due: date
    line: str = ""  # 47 digits when paid by slip, empty for deposit
    bank: object | None = None  # nfse.BankAccount
    banks: tuple = ()  # every account of the invoice; Mega's registered accounts pick one
    files: list[tuple[str, str]] = field(default_factory=list)  # (name in WebFile, description)
    series: str = "UN"
    justification: list[str] = field(default_factory=list)  # lines seen on screen
    clipboard: str = ""  # exact text, when the browser received the remote clipboard
    outcome: str = ""
    measurement_opened: bool = False  # this run already clicked Editar in Medições
    folder: object | None = None  # Path of the downloaded files
    attachments_verified: bool = False  # the Anexos grid was read with every description
    waived: set[str] = field(default_factory=set)  # checks the operator chose to go past
    notes: list[str] = field(default_factory=list)  # what the operator decided, for the report


def money(value: Decimal) -> str:
    """Decimal as Mega shows it: 22.000,00."""
    return f"{value:,.2f}".replace(",", "#").replace(".", ",").replace("#", ".")


def digits(text: str) -> str:
    return re.sub(r"\D", "", text)


def left(box: Box) -> int:
    return box.x - box.width // 2


def read(image, area=None) -> list[Box]:
    if area is None:
        return vision.read_screen(image)
    return vision.read_region(image, area)


def look(image, check, area=None):
    """check(boxes) on the fast reading, and on the careful one when it finds nothing."""
    return vision.confirm(lambda: check(read(image, area)))


def find_all(boxes: Sequence[Box], label: str, where=lambda box: True) -> list[Box]:
    """Best matches of a label, top to bottom."""
    return sorted(match_text([box for box in boxes if where(box)], label), key=lambda b: (b.y, b.x))


def find(boxes: Sequence[Box], label: str, where=lambda box: True) -> Box | None:
    matches = find_all(boxes, label, where)
    return matches[0] if matches else None


def has(boxes: Sequence[Box], text: str) -> bool:
    wanted = normalize(text)
    return any(wanted in normalize(box.text) for box in boxes)


def error_message(boxes: Sequence[Box]) -> str | None:
    """Text of a Mega error window, when one is on screen."""
    title = next((box for box in boxes if normalize(box.text) == "erro"), None)
    if title is None:
        return None
    return " ".join(
        box.text for box in sorted(boxes, key=lambda b: (b.y, b.x)) if title.y < box.y < title.y + 160
    )


def wait(screen: RemoteScreen, check, what: str, *, timeout: float = 60, area=None):
    """Wait until check(boxes) returns something; stop at once on an error window.

    With `area`, only that part is read. When the expected thing takes too long,
    the careful engine reads too, and the whole screen is checked for an error.
    """
    checked = time.monotonic()

    def attempt(image):
        boxes = read(image, area)
        result = check(boxes)
        return boxes, result, result is not None and result is not False

    def probe(image):
        nonlocal checked
        boxes, result, found = attempt(image)
        whole = boxes if area is None else None
        if not found and time.monotonic() - checked > 3:
            runlog.event("wait:releitura_precisa", o_que=what, motivo="3s sem achar na leitura rápida")
            with vision.accurate():
                boxes, result, found = attempt(image)
                whole = boxes if area is None else read(image)
            checked = time.monotonic()
        message = error_message(whole) if whole is not None else None
        if message:
            runlog.event("wait:janela_de_erro", level="ERRO", o_que=what, mensagem=message)
            screen.save_failure(f"erro-mega-{what}")
            raise ScreenError(f"O Mega mostrou um erro: {message}")
        return (result,) if found else None

    return screen.wait_for(probe, what, timeout_seconds=timeout)[0]


def wait_label(
    screen: RemoteScreen, label: str, *, where=lambda box: True, timeout: float = 60, area=None
) -> Box:
    return wait(
        screen, lambda boxes: find(boxes, label, where), f"'{label}'", timeout=timeout, area=area
    )


def click_label(
    screen: RemoteScreen, label: str, *, where=lambda box: True, timeout: float = 30, area=None,
    target: str | None = None,
) -> None:
    """Click a label. With a `target` the fixed point is clicked and nothing is read; the label
    is read only the first time (the point is then learned), which is what the layout is for."""
    if target is not None:
        screen.go(target, lambda: wait_label(screen, label, where=where, timeout=timeout, area=area))
    else:
        screen.click_box(wait_label(screen, label, where=where, timeout=timeout, area=area))
    screen.wait_stable()


def stop_on_error(image) -> None:
    message = error_message(read(image))
    if message:
        raise ScreenError(f"O Mega mostrou um erro: {message}")


def wait_closed(screen: RemoteScreen, window, what: str, *, timeout: float = 30) -> None:
    """Wait until both engines agree that window(boxes) finds nothing."""

    def probe(image):
        stop_on_error(image)
        return True if look(image, window) is None else None

    screen.wait_for(probe, what, timeout_seconds=timeout)


def gone(screen: RemoteScreen, label: str, *, timeout: float = 30) -> None:
    wait_closed(screen, lambda boxes: find(boxes, label), f"fechamento de '{label}'", timeout=timeout)


def reveal(screen: RemoteScreen, label: str, x: int, y: int, *, down: bool = True) -> Box:
    """Turn the wheel over (x, y) until the label shows up."""
    for _ in range(8):
        box = look(screen.wait_stable(), lambda boxes: find(boxes, label))
        if box is not None:
            return box
        screen.scroll(x, y, 400 if down else -400)
    raise ScreenError(f"Não encontrei '{label}' mesmo rolando a janela.")


def question(boxes: Sequence[Box]) -> tuple[Box, Box, str] | None:
    """The Sim and Não buttons of a question on screen, and its text."""
    for yes in find_all(boxes, "Sim"):
        no = find(boxes, "Não", lambda b: abs(b.y - yes.y) <= 8 and b.x > yes.x)
        if no is not None:
            text = " ".join(
                box.text
                for box in sorted(boxes, key=lambda b: (b.y, b.x))
                if yes.y - 110 < box.y < yes.y - 12 and abs(box.x - no.x) < 320
            )
            return yes, no, text
    return None


def button_below(boxes: Sequence[Box], label: str, anchor: Box) -> Box | None:
    """The first Confirmar or Cancelar under an anchor, which belongs to the front window."""
    partner = "Cancelar" if label == "Confirmar" else "Confirmar"
    for box in find_all(boxes, label, lambda b: b.y > anchor.y):
        if find(boxes, partner, lambda b: abs(b.y - box.y) <= 8):
            return box
    return None


def line_at(image, region) -> str:
    return vision.read_line(image, region).strip()


def region_around(x: int, y: int, before: int, after: int) -> tuple[int, int, int, int]:
    return x - before, y - 9, x + after, y + 10


def shows(image, region, text: str, *, whole: bool = False) -> bool:
    return vision.confirm(lambda: _reads(image, region, text, whole))


def _reads(image, region, text: str, whole: bool) -> bool:
    seen, wanted = line_at(image, region), normalize(text)
    if not wanted:  # a value such as the series "-"
        return seen.strip(" |_[]") == text
    return wanted == normalize(seen) if whole else wanted in normalize(seen)


def fill(screen: RemoteScreen, x: int, y: int, text: str, region, what: str, *, tab: bool = True) -> None:
    if shows(screen.capture(), region, text, whole=True):
        return
    runlog.event("fill", campo=what, valor=text)
    for attempt in range(1, 3):  # the remote session sometimes loses what was typed
        runlog.event("fill:tentativa", campo=what, n=attempt)
        screen.click(x, y)
        screen.pause(0.1)
        screen.press("End")
        screen.press("Shift+Home")
        screen.type_text(text)
        if tab:
            screen.press("Tab")
        image = screen.wait_stable(settle_seconds=0.3)
        ok = shows(image, region, text, whole=True)
        runlog.event("fill:conferencia", campo=what, esperado=text, lido=line_at(image, region), ok=bool(ok))
        if ok:
            return
    screen.save_failure(f"fill-{what}")
    raise ScreenError(f"O campo {what} não ficou com '{text}' (li '{line_at(image, region)}').")


def choose(
    screen: RemoteScreen, x: int, y: int, option: str, region, what: str, *, whole: bool = False
) -> None:
    """Pick a drop-down option by clicking it in the open list."""
    if shows(screen.capture(), region, option, whole=whole):
        return
    screen.click(x, y)
    screen.wait_stable()
    wanted = normalize(option)
    near = lambda box: box.y > y + 8 and abs(box.x - x) < 220

    def visible() -> list[Box]:
        area = (x - 260, y + 8, x + 340, y + 430)
        return [box for box in read(screen.capture(), area) if near(box)]

    def matching(boxes: list[Box]) -> list[Box]:
        if not wanted:
            return [box for box in boxes if box.text.strip() == option]
        exact = [box for box in boxes if normalize(box.text) == wanted]
        # A whole field must not take a longer option, such as "Medição Em Uso?".
        return exact if whole else exact or [box for box in boxes if wanted in normalize(box.text)]

    # No wheel here: over the grid it walks down the rows before the field is filled.
    matches = vision.confirm(lambda: matching(visible()))
    runlog.event("choose", campo=what, opcao=option, candidatos=[box.text for box in matches])
    if len({box.text.strip().casefold() for box in matches}) == 1:
        screen.click_box(matches[0])
    else:
        # Some lists only accept typing.
        runlog.event("choose:digitando", campo=what, motivo="opção não única/ausente na lista")
        screen.type_text(option)
    screen.press("Tab")
    image = screen.wait_stable()
    ok = shows(image, region, option, whole=whole)
    runlog.event("choose:conferencia", campo=what, esperado=option, lido=line_at(image, region), ok=bool(ok))
    if not ok:
        screen.save_failure(f"choose-{what}")
        raise ScreenError(f"Não consegui escolher '{option}' em {what}.")


def customer_in_mega(customer: str, aliases=()) -> str:
    """The name Mega shows for the invoice customer.

    The invoice carries the legal name (such as "SEQ18 EMPREENDIMENTOS ...") while the Mega
    windows are titled by the SPE; `orion.spe_aliases` in the config maps one to the other.
    """
    flat = normalize(customer)
    for written, shown in aliases:
        if normalize(written) in flat:
            return shown
    return customer


def same_branch(title: str, customer: str) -> bool:
    """Whether a window title names the invoice customer.

    Branch names share long endings, so each distinctive word must appear.
    """
    generic = {"empreendimento", "empreendimentos", "imobiliario", "imobiliarios", "ltda", "filial"}
    words = [normalize(word) for word in re.split(r"[^\w]+", customer)]
    # A cut-off generic word ("IMOBILIARI" for "imobiliario") is as generic as the whole one.
    words = [
        word for word in words
        if len(word) >= 4 and not any(g.startswith(word) or word.startswith(g) for g in generic)
    ]
    flat = normalize(title)

    def present(word: str) -> bool:
        if word in flat:
            return True
        size = len(word)
        return size >= 6 and any(
            SequenceMatcher(None, word, flat[start : start + size]).ratio() >= 0.83
            for start in range(len(flat) - size + 1)
        )

    return bool(words) and all(present(word) for word in words)


def title_text(boxes: Sequence[Box], title: Box) -> str:
    """Whole title of a window. The OCR may split it at a wide gap, such as "INDAIATUBA  -".

    Joins the boxes on the title's line, from the first one to the box that holds the "]".
    """
    row = sorted(
        (b for b in boxes if abs(b.y - title.y) <= 8 and b.x + b.width // 2 >= title.x - title.width // 2 - 4),
        key=lambda b: b.x,
    )
    parts: list[str] = []
    for box in row:
        parts.append(box.text.strip())
        if "]" in box.text:
            break
    return re.sub(r"\s+", " ", " ".join(parts)).strip() or title.text


def waived(entry, kind: str, **info) -> bool:
    """True when the operator chose to go past this check."""
    if kind in getattr(entry, "waived", ()):
        runlog.event("divergencia:aceita_pelo_operador", tipo=kind, **info)
        return True
    return False


def check_spe(screen: RemoteScreen, title: Box, entry) -> None:
    """The open window must belong to the invoice customer, else raise a Divergence.

    The whole title line is read, quickly and then carefully, before any doubt is raised.
    """
    if waived(entry, "spe"):
        return
    image = screen.capture()
    region = (0, max(0, title.y - 14), image.shape[1], title.y + 14)

    def full_title() -> str:
        return title_text(read(image, region), title)

    seen = [title.text]

    def matches() -> bool:
        seen[0] = full_title()
        return same_branch(seen[0], entry.customer_name)

    if vision.confirm(matches):
        return
    runlog.warn("divergencia:spe", esperado=entry.customer_name, lido=seen[0])
    screen.save_failure("divergencia-spe")
    raise Divergence(
        "spe",
        f"a SPE aberta não é a do tomador da nota ({entry.customer_name}). Título: {seen[0]}",
        campo="SPE", esperado=entry.customer_name, lido=seen[0], fix="customer_name",
    )


def window_title(boxes: Sequence[Box], prefix: str) -> Box | None:
    """The title bar of a Mega window, such as 'Medições [SPE ...]'."""
    wanted = normalize(prefix)
    for box in sorted(boxes, key=lambda b: b.y):
        text = box.text.lstrip(" §")
        if "[" in text and SequenceMatcher(None, wanted, normalize(text.split("[")[0])).ratio() >= 0.7:  # OCR: "Medig6es"
            return box
    return None


def close_window(screen: RemoteScreen, title: Box) -> None:
    """Click the red X at the right end of a window title bar."""
    image = screen.capture()
    strip = image[max(0, title.y - 8) : title.y + 9].astype(int)
    blue, green, red = strip[..., 0], strip[..., 1], strip[..., 2]
    columns = np.flatnonzero(((red > 170) & (green < 110) & (blue < 110)).mean(axis=0) > 0.5)
    columns = columns[columns > title.x]
    if columns.size < 10:
        raise ScreenError("Não encontrei o botão de fechar a janela.")
    screen.click(int(columns[columns < columns[0] + 45].mean()), title.y)
    screen.wait_stable()


def row_y(boxes: Sequence[Box], below: int, value: str) -> int | None:
    """Height of the first grid row, under `below`, that holds a whole number."""
    pattern = re.compile(rf"(?<![\d.,]){re.escape(value)}(?![\d.,])")
    for box in sorted(boxes, key=lambda b: b.y):
        if box.y > below + 8 and pattern.search(box.text):
            return box.y
    return None


def row_text(boxes: Sequence[Box], y: int) -> str:
    return " ".join(box.text for box in sorted(boxes, key=lambda b: b.x) if abs(box.y - y) <= 7)


def is_tab(box: Box) -> bool:
    """A tab sits above the grid header; the column "Contrato" must not pass for it."""
    return box.y < TABS_BELOW


def has_tab(boxes: Sequence[Box], name: str) -> bool:
    """Exact word: "Contrato" or "Documento" labels must not pass for the tabs."""
    return any(normalize(box.text) == normalize(name) for box in boxes)


def open_module(screen: RemoteScreen, favorite: str, ready) -> None:
    """Open a module from the favorites menu, unless it is already on screen."""
    if look(screen.capture(), ready, TOP):
        return

    def entry(boxes):
        # Wait for the menu itself: modules also have a tab with the same word.
        menu = find(boxes, "Favoritos")
        if menu is None:
            return None
        # The menu repeats the word in the smaller path text, below the entry itself.
        return find(boxes, favorite, lambda box: box.x < 420 and box.y > menu.y)

    screen.click_box(
        screen.open_favorites(
            lambda image: look(image, entry, (0, 0, 430, 4000)), f"favorito {favorite}"
        )
    )
    wait(screen, ready, f"módulo {favorite}", timeout=90, area=TOP)
    screen.wait_stable()


def search(screen: RemoteScreen, campo: str, value: str, *, tipo: str | None = None) -> None:
    """Use the search bar of a module, opening it by its magnifier when collapsed.

    Tipo is left as it is unless given; callers check the exact row afterwards.
    """
    def bar(boxes):
        return boxes if all(find(boxes, name) for name in ("Campo", "Tipo", "Valor")) else None

    image = screen.capture()
    boxes = look(image, bar, TOP) or read(image, TOP)
    label = find(boxes, "Campo")
    runlog.event("search:barra", campo=campo, valor=value, tipo=tipo, aberta=label is not None,
                 textos_lidos_no_topo=[box.text for box in boxes][:60])
    if label is None:
        # The magnifier of the collapsed bar sits at a fixed spot of the Mega window.
        # Never derive it from the "CONTRATOS" text: the grid column "Contrato" matches it too.
        for attempt in (1, 2):
            runlog.event("search:clicar_lupa", tentativa=attempt, x=MAGNIFIER[0], y=MAGNIFIER[1])
            screen.go("lupa_busca", lambda: MAGNIFIER)
            try:
                boxes = wait(screen, bar, "barra de busca", timeout=6, area=TOP)
                break
            except ScreenError:
                if attempt == 2:
                    raise
        label = find(boxes, "Campo")
    same_row = lambda box: abs(box.y - label.y) <= 8
    kind, text = find(boxes, "Tipo", same_row), find(boxes, "Valor", same_row)
    if kind is None or text is None:
        raise ScreenError("Não reconheci a barra de busca.")
    y = label.y + 18
    choose(
        screen, label.x + 30, y, campo, region_around(label.x, y, 22, 82), "Campo", whole=True
    )
    if tipo is not None:
        choose(screen, kind.x + 10, y, tipo, region_around(kind.x, y, 22, 70), "Tipo")
    fill(screen, text.x + 20, y, value, region_around(text.x, y, 20, 95), "Valor", tab=False)
    screen.press("Enter")  # filters; no click on the magnifier
    screen.wait_stable(settle_seconds=0.5, timeout_seconds=90)


def select_contract(screen: RemoteScreen, contrato: str) -> None:
    """Filter the CONTRATOS tab by number and select the row."""
    try:
        click_label(screen, "CONTRATOS", area=TOP, where=is_tab, timeout=4, target="aba_contratos")
    except ScreenError:
        # A focused tab is not always read; it is then already the one in front.
        runlog.event("aba:contratos_nao_lida", motivo="aba em foco ou fora da leitura")
    search(screen, "Contrato", contrato)
    header = wait_label(screen, "Fornecedor", area=TOP)
    try:
        y = wait(
            screen, lambda b: row_y(b, header.y, contrato), "contrato filtrado",
            timeout=20, area=TOP,
        )
    except ScreenError as exc:
        raise BusinessException(
            f"o contrato {contrato} não aparece na SPE aberta no Mega"
        ) from exc
    screen.click(header.x, y)
    screen.wait_stable()


def close_windows(screen: RemoteScreen, *, discard: bool) -> None:
    """Close the windows of a launch, front first, without ever confirming.

    A question is answered "Não" only when `discard`, that is, when nothing was
    meant to be saved; otherwise it is left for the operator.
    """
    def blocking(boxes):
        markers = ("Nova pasta", "Origem anexo", "Dia da Semana", "Gerar Parcelas")
        titles = ("Medições", "Notas Fiscais de medição", "Contas do Agente")
        return (
            question(boxes) is not None
            or error_message(boxes) is not None
            or any(window_title(boxes, name) for name in titles)
            or any(find(boxes, name) for name in markers)
        )

    for _ in range(10):
        image = screen.wait_stable()
        boxes = read(image)
        if not blocking(boxes):
            with vision.accurate():  # "nothing is open" must come from both engines
                boxes = read(image)
        asked = question(boxes)
        if asked is not None:
            if not discard:
                raise ScreenError(f"Há uma pergunta na tela ({asked[2]}); responda no navegador.")
            screen.click_box(asked[1])
            continue
        if error_message(boxes):
            ok = find(boxes, "OK")
            if ok is None:
                raise ScreenError("Há um erro do Mega na tela que não consegui fechar.")
            screen.click_box(ok)
            continue
        if find(boxes, "Nova pasta"):
            screen.press("Escape")
            continue
        cancel = None
        for marker in ("Origem anexo", "Dia da Semana"):
            anchor = find(boxes, marker)
            cancel = cancel or (anchor and button_below(boxes, "Cancelar", anchor))
        if cancel is not None:
            screen.click_box(cancel)
            continue
        picker = window_title(boxes, "Contas do Agente")
        if picker is not None:
            close_window(screen, picker)
            continue
        anchor = find(boxes, "Gerar Parcelas")
        cancel = anchor and button_below(boxes, "Cancelar", anchor)
        if cancel is not None:
            screen.click_box(cancel)
            continue
        window = window_title(boxes, "Medições") or window_title(boxes, "Notas Fiscais de medição")
        if window is None:
            return
        close_window(screen, window)
    raise ScreenError("Não consegui fechar as janelas abertas no Mega.")
