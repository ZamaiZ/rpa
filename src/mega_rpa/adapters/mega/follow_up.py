"""Follow-Up de Medições: list released measurements without invoice and export attachments.

Read-only by construction: the only buttons used are Filtrar, Exportar, Salvar,
OK and Cancelar. Confirmar, Inserir and Excluir are never clicked. Any
unexpected screen stops the run instead of guessing.
"""

from __future__ import annotations

import csv
import json
import re
import time
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

import cv2
import numpy as np

from ...browser.downloads import DownloadCollector, safe_file_name, save_download
from ...documents.review import MANIFEST
from ...observability import runlog
from ...errors import BrowserAutomationError, ScreenError
from . import vision
from .save_dialog import SaveDenied, denial, dismiss_denial, folder_name, save_into_webfile
from .screen import RemoteScreen
from .vision import Box, match_text, normalize


# The Anexos window shows about 13 rows; from here on there may be more below.
_ROWS_THAT_MAY_SCROLL = 11
_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png", ".xml", ".xlsx", ".xls", ".docx", ".zip"}
_MAX_ROWS = 500


@dataclass(slots=True)
class Measurement:
    contrato: str
    medicao: str
    fornecedor: str
    data_pagamento: str
    valor: str
    situacao: str = ""
    arquivos: list[str] = field(default_factory=list)
    remotos: dict[str, str] = field(default_factory=dict)  # local name to name in WebFile
    filial: str = ""  # title of the attachment window

    @property
    def key(self) -> tuple[str, str]:
        return self.contrato, self.medicao


@dataclass(frozen=True, slots=True)
class Attachment:
    descricao: str
    nome: str
    x: int
    y: int


def next_week(today: date) -> tuple[date, date]:
    """Monday to Sunday of the week after `today`."""
    monday = today + timedelta(days=7 - today.weekday())
    return monday, monday + timedelta(days=6)


def _left(box: Box) -> int:
    return box.x - box.width // 2


def _single(boxes: Sequence[Box], label: str, *, where=lambda box: True) -> Box | None:
    matches = [box for box in match_text([box for box in boxes if where(box)], label)]
    return matches[0] if len(matches) == 1 else None


# --- grid -------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Grid:
    header_y: int
    contrato: int
    medicao: int
    data_med: int
    inicio: int
    data_pagamento: int
    valor: int


def read_grid_header(boxes: Sequence[Box]) -> Grid | None:
    supplier = _single(boxes, "Fornecedor")
    if supplier is None:
        return None
    header = [box for box in boxes if abs(box.y - supplier.y) <= 8]
    found = {
        name: _single(header, label)
        for name, label in (
            ("contrato", "Contrato"),
            ("medicao", "Medição"),
            ("data_med", "Dt. Med."),
            ("inicio", "Início"),
            ("data_pagamento", "Dt. Pgto."),
            ("valor", "Valor"),
        )
    }
    if any(box is None for box in found.values()):
        return None
    return Grid(supplier.y, **{name: box.x for name, box in found.items()})


_DATE = re.compile(r"\d{2}/\d{2}/20\d{2}")
_MONEY = re.compile(r"\d{1,3}(?:\.\d{3})*,\d{2}")


def _first(pattern: re.Pattern, text: str) -> str:
    """The value inside a cell text; the OCR joins neighbours ("650,00 Lib" from the status column)."""
    found = pattern.search(text)
    return found.group() if found else text


def read_row(boxes: Sequence[Box], grid: Grid, y: int) -> Measurement:
    cells = sorted((box for box in boxes if abs(box.y - y) <= 8), key=lambda box: box.x)

    def column(center: int) -> str:
        near = [box for box in cells if abs(box.x - center) <= 48]
        return min(near, key=lambda box: abs(box.x - center)).text.strip() if near else ""

    contrato, medicao = column(grid.contrato), column(grid.medicao)
    if not (contrato.isdigit() and medicao.isdigit()):
        raise ScreenError(f"Não li com certeza contrato e medição da linha ('{contrato}', '{medicao}').")
    supplier = " ".join(
        box.text for box in cells if grid.data_med + 45 < box.x < grid.inicio - 45
    )
    supplier = re.sub(r"^\s*\d{2,6}(?:[\s|]+|(?=[^\d.,\s|]))", "", supplier).strip()
    return Measurement(
        contrato, medicao, supplier,
        _first(_DATE, column(grid.data_pagamento)), _first(_MONEY, column(grid.valor)),
    )


def read_selected_row(image, grid: Grid, y: int) -> Measurement:
    """OCR the whole row; the supplier code is blanked so it cannot merge with the name.

    Cell-by-cell recognition is faster but misreads digits on the highlighted row.
    """
    clean = image.copy()
    clean[y - 9 : y + 10, grid.data_med + 48 : grid.data_med + 134] = 255
    # These values are not known beforehand: the fast reading is taken only when
    # every cell has the expected shape, otherwise the careful engine reads the row.
    try:
        quick = read_row(vision.read_strip(clean, y), grid, y)
    except ScreenError:
        quick = None
    if quick is not None and _plausible(quick):
        return quick
    with vision.accurate():
        return read_row(vision.read_strip(clean, y), grid, y)


def _plausible(item: Measurement) -> bool:
    return bool(
        re.fullmatch(r"\d{4}", item.contrato)
        and re.fullmatch(r"\d{5}", item.medicao)
        and re.fullmatch(r"\d{2}/\d{2}/20\d{2}", item.data_pagamento)
        and re.fullmatch(r"\d{1,3}(?:\.\d{3})*,\d{2}", item.valor)
        and item.fornecedor
    )


def _grid_bounds(image, grid: Grid) -> tuple[int, int, int, int]:
    return grid.contrato, grid.valor, grid.header_y + 10, image.shape[0] - 90


def selected_y(image, grid: Grid) -> int | None:
    return vision.selected_row_y(image, *_grid_bounds(image, grid))


def invoice_state(image) -> bool | None:
    """True or False for the Notas Fiscais tab; None while the tab is not on screen.

    An empty list is blank below the column header; a record paints a text row.
    """
    header = vision.match_template(image, "col_nota_fiscal")
    if header is None:
        return None
    return vision.has_dark_content(
        image, (header.x - 220, header.y + 11, header.x + 620, header.y + 29)
    )


# --- attachments ------------------------------------------------------------


def read_attachments(boxes: Sequence[Box]) -> list[Attachment]:
    description = _single(boxes, "Descrição")
    name = _single(boxes, "Nome arquivo")
    public = _single(boxes, "Público")
    cancel = _single(boxes, "Cancelar")
    if description is None or name is None or public is None or cancel is None:
        raise ScreenError("Não reconheci a janela de Anexos.")
    body = [box for box in boxes if description.y + 10 < box.y < cancel.y - 20]
    found = []
    for anchor in sorted(body, key=lambda box: box.y):
        if not _left(description) - 15 <= _left(anchor) < _left(name) - 15:
            continue
        file_name = " ".join(
            box.text
            for box in body
            if abs(box.y - anchor.y) <= 6 and _left(name) - 15 <= _left(box) < _left(public) - 10
        )
        found.append(Attachment(anchor.text.strip(), file_name.strip(), anchor.x, anchor.y))
    return found


# --- screen actions ---------------------------------------------------------


def _template(screen: RemoteScreen, name: str, what: str, *, timeout: float = 60) -> Box:
    return screen.wait_for(lambda image: vision.match_template(image, name), what, timeout_seconds=timeout)


def _absent(screen: RemoteScreen, name: str, what: str, *, timeout: float = 30) -> None:
    screen.wait_for(
        lambda image: vision.match_template(image, name) is None or None, what, timeout_seconds=timeout
    )


def _close_leftovers(screen: RemoteScreen) -> None:
    """Close dialogs left open by a previous attempt, always without confirming."""
    if denial(vision.read_screen(screen.capture())) is not None:
        dismiss_denial(screen)
    for _ in range(5):
        image = screen.capture()
        names = ("salvar_como", "campo_nome", "nome_arquivo")
        if all(vision.match_template(image, name) is None for name in names):
            return
        screen.press("Escape")
        screen.wait_stable(settle_seconds=0.5)
    raise ScreenError("Há uma janela aberta que não consegui fechar; feche no navegador e tente de novo.")


def _open_module(screen: RemoteScreen) -> None:
    """Leave the filters tab of Follow-Up on screen."""

    def filters(image):
        return vision.match_template(image, "filtrar")

    def tab(image):
        return vision.confirm(
            lambda: _single(vision.read_region(image, (60, 60, 320, 220)), "FILTROS")
        )

    if screen.poll(filters, timeout_seconds=1):
        return
    # After a retry the module is already open, usually on the results tab.
    open_tab = tab(screen.capture())
    if open_tab is None:
        def entry(image):
            area = (60, 0, 420, image.shape[0])

            def look():
                boxes = vision.read_region(image, area)
                return _single(boxes, "Follow-up de medições") or _single(boxes, "Follow-Up Medições")

            return vision.confirm(look)

        screen.click_box(screen.open_favorites(entry, "menu de favoritos"))
        if screen.poll(filters, timeout_seconds=60) is None:
            open_tab = screen.wait_for(tab, "aba Filtros", timeout_seconds=30)
    if open_tab is not None:
        screen.go("aba_filtros", lambda: open_tab)
        _template(screen, "filtrar", "filtros do Follow-Up")
    screen.wait_stable()


def _field_enabled(image, x: int, y: int) -> bool:
    # A disabled field is pinkish grey; an enabled one has pure white pixels.
    return bool(image[y - 5 : y + 6, x - 30 : x + 20].min(axis=2).max() >= 253)


def _type_date(
    screen: RemoteScreen, name: str, x: int, y: int, value: date, *, focused: bool = False
) -> None:
    """`focused`: the first try relies on Tab from the previous field instead of a click."""
    wanted = f"{value:%d%m%Y}"

    def shows(image) -> bool | None:
        region = (x - 36, y - 9, x + 34, y + 10)
        return vision.confirm(lambda: normalize(vision.read_line(image, region)).startswith(wanted)) or None

    runlog.event("data:digitar", campo=name, valor=f"{value:%d/%m/%Y}", x=x, y=y)
    if shows(screen.capture()):
        runlog.event("data:ja_preenchida", campo=name)
        return
    slashed = f"{value:%d/%m/%Y}"
    # The remote field sometimes scrambles the digits; the later tries clear it first.
    for n, (text, clear) in enumerate(((wanted, False), (slashed, False), (wanted, True), (slashed, True)), 1):
        runlog.event("data:tentativa", campo=name, n=n, formato=text, limpar=clear)
        if not (focused and n == 1):
            screen.go(name, lambda: (x, y))
            screen.pause(0.4)
        if clear:
            screen.press("End")
            screen.press("Shift+Home")
            screen.press("Delete")
        screen.press("Home")
        screen.type_text(text)
        screen.press("Tab")
        screen.wait_stable(settle_seconds=0.6)
        ok = shows(screen.capture())
        runlog.event("data:conferencia", campo=name, n=n, esperado=wanted, ok=bool(ok))
        if ok:
            return
    screen.save_failure(f"data-{name}")
    raise ScreenError(f"O campo de data não ficou com {value:%d/%m/%Y}.")


def _apply_filters(screen: RemoteScreen, start: date, end: date) -> None:
    size = screen.size()
    first_point = screen.coords.get(size, "data_inicio")
    last_point = screen.coords.get(size, "data_fim")
    if first_point is None or last_point is None:
        paid = _template(screen, "dt_pagamento", "opção Dt. Pagamento")
        first_point, last_point = (paid.x - 20, paid.y + 23), (paid.x - 20, paid.y + 45)
    field_x, first_y = first_point
    last_y = last_point[1]
    if not _field_enabled(screen.capture(), field_x, first_y):
        screen.go("dt_pagamento", lambda: _template(screen, "dt_pagamento", "opção Dt. Pagamento"))
        screen.wait_for(
            lambda image: _field_enabled(image, field_x, first_y) or None,
            "campo de data habilitado",
            timeout_seconds=20,
        )
    _type_date(screen, "data_inicio", field_x, first_y, start)
    _type_date(screen, "data_fim", field_x, last_y, end, focused=True)

    def radios_enabled(image) -> bool | None:
        radio = vision.match_template(image, "liberada")
        if radio is None:
            return None
        patch = image[radio.y - 7 : radio.y + 8, radio.x - 25 : radio.x + 25]
        return True if patch.max(axis=2).min() < 60 else None

    if screen.poll(radios_enabled, timeout_seconds=0.5) is None:
        screen.go("situacao", lambda: _template(screen, "situacao", "filtro Situação"))
        screen.wait_for(radios_enabled, "opções de Situação habilitadas", timeout_seconds=20)
    screen.go("liberada", lambda: _template(screen, "liberada", "opção Liberada"))
    screen.wait_stable(settle_seconds=0.2)
    screen.go("filtrar", lambda: _template(screen, "filtrar", "botão Filtrar"))
    _absent(screen, "filtrar", "tabela de medições", timeout=150)
    screen.wait_stable(settle_seconds=0.5, timeout_seconds=90)


def _read_grid(screen: RemoteScreen) -> Grid | None:
    """Read the column header, right above the first row; None when there are no rows."""

    def header(image):
        y = vision.selected_row_y(image, 100, image.shape[1] - 80, 100, int(image.shape[0] * 0.6))
        if y is None:
            return None
        top = int(image.shape[0] * 0.45)
        return vision.confirm(
            lambda: read_grid_header(vision.read_strip(image, y - 19))
        ) or vision.confirm(
            lambda: read_grid_header(vision.read_region(image, (60, 0, image.shape[1], top)))
        )

    return screen.poll(header, timeout_seconds=20)


def _details_open(image):
    return vision.match_template(image, "tab_notas") or vision.match_template(image, "col_nota_fiscal")


def _menu_point(outros, offset_y: int) -> tuple[int, int]:
    button = outros()
    return button.x - 48, button.y + offset_y


def _others_menu(screen: RemoteScreen, key: str, offset_y: int, opened, what: str) -> None:
    """Alt+U then the menu letter; click the menu when the shortcut does not get through."""
    screen.press("Alt+u")
    screen.pause(0.5)
    screen.press(key)
    if screen.poll(opened, timeout_seconds=12) is not None:
        return
    screen.press("Escape")
    screen.pause(0.5)
    button = None

    def outros():
        nonlocal button
        button = _template(screen, "outros", "botão Outros", timeout=10)
        return button

    screen.go("outros", outros)
    screen.pause(0.8)
    screen.go(f"outros_{key}", lambda: (button.x - 48, button.y + offset_y) if button else _menu_point(outros, offset_y))
    screen.wait_for(opened, what, timeout_seconds=30)


def _show_invoices_tab(screen: RemoteScreen) -> None:
    if screen.poll(_details_open, timeout_seconds=0.5) is None:
        _others_menu(screen, "d", 21, _details_open, "painel de Detalhes")
    screen.wait_stable()
    if vision.match_template(screen.capture(), "col_nota_fiscal") is None:
        screen.go("tab_notas", lambda: _template(screen, "tab_notas", "aba Notas Fiscais"))
        _template(screen, "col_nota_fiscal", "lista de Notas Fiscais")
    screen.wait_stable()


def _open_save_dialog(screen: RemoteScreen) -> None:
    def saving(image):
        return vision.match_template(image, "salvar_como")

    screen.press("Alt+e")
    if screen.poll(saving, timeout_seconds=6) is not None:
        return

    def denied_ok():
        boxes = vision.read_screen(screen.capture())
        denied = any(word in normalize(box.text) for box in boxes for word in ("negad", "permiss"))
        return _single(boxes, "OK") if denied else None

    ok = denied_ok()
    if ok is None:
        screen.go("exportar", lambda: _template(screen, "exportar", "botão Exportar", timeout=10))
        if screen.poll(saving, timeout_seconds=8) is not None:
            return
        ok = denied_ok()
    if ok is not None:
        screen.go("exportar_ok_erro", lambda: ok)
    screen.wait_for(saving, "janela Salvar como", timeout_seconds=30)


def _with_extension(path: Path) -> Path:
    """Name a file after its content when the server sent no usable extension."""
    if path.suffix.lower() in _EXTENSIONS:
        return path
    with path.open("rb") as source:
        head = source.read(4)
    signatures = ((b"%PDF", ".pdf"), (bytes([0x89]) + b"PNG", ".png"), (bytes([0xFF, 0xD8]), ".jpg"))
    for magic, extension in signatures:
        if head.startswith(magic):
            target = path.with_name(path.name + extension)
            if target.exists():
                target = path.with_name(f"{path.name}-{datetime.now():%H%M%S%f}{extension}")
            return path.rename(target)
    return path


# The same name once more (the file may still be busy), then new names.
_PREFIXES = ("", "", "v2_", "v3_")


def _receive(screen: RemoteScreen, downloads: DownloadCollector, *, timeout_seconds: float = 60):
    """Wait for the download, noticing a refusal that Mega shows after the dialog closes."""
    deadline = time.monotonic() + timeout_seconds
    careful_at = time.monotonic() + 5
    while not downloads.pending:
        image = screen.capture()
        refused = denial(vision.read_screen(image))
        if refused is None and time.monotonic() >= careful_at:
            with vision.accurate():
                refused = denial(vision.read_screen(image))
            careful_at = time.monotonic() + 15
        if refused:
            raise SaveDenied(refused)
        if time.monotonic() >= deadline:
            raise BrowserAutomationError(f"O download não chegou em {timeout_seconds:.0f} segundos.")
        screen.pause(0.5)
    return downloads.next()


def _export(
    screen: RemoteScreen, downloads: DownloadCollector, item: Attachment, folder: Path, medicao: str
) -> tuple[Path, str]:
    for attempt, prefix in enumerate(_PREFIXES, start=1):
        screen.click(item.x, item.y)
        screen.wait_stable(settle_seconds=0.3)
        downloads.pending.clear()
        _open_save_dialog(screen)
        try:
            save_into_webfile(screen, medicao, prefix=prefix)
            download = _receive(screen, downloads)
            break
        except SaveDenied as exc:
            refused = str(exc)
            runlog.warn("webfile:acesso_negado", tentativa=attempt, de=len(_PREFIXES), recusado=str(refused))
            print(f"    acesso negado no WebFile (tentativa {attempt} de {len(_PREFIXES)}): {refused}")
            # Close the refusal and the dialog; the next try opens "Salvar como" again and
            # walks Rede > tsclient > WebFile > folder from the start.
            dismiss_denial(screen)
            screen.pause(1)
        except BrowserAutomationError as exc:
            raise ScreenError(
                f"Salvei em WebFile, pasta {folder_name(medicao)}, mas o navegador não recebeu o download."
            ) from exc
    else:
        raise ScreenError(
            f"O servidor negou gravar em WebFile, pasta {folder_name(medicao)}, "
            f"em {len(_PREFIXES)} tentativas: {refused}"
        )
    remote = re.split(r"[\\/]", download.suggested_filename)[-1]
    # The local copy keeps the attachment name; WebFile keeps the one actually written.
    name = remote.removeprefix(prefix)
    # The Save dialog may suggest the name without its extension.
    extension = Path(item.nome).suffix.lower()
    if extension in _EXTENSIONS and Path(name).suffix.lower() not in _EXTENSIONS:
        name += extension
    return _with_extension(save_download(download, folder, name)), remote


def _attachment_list(image) -> list[Attachment] | None:
    name = vision.match_template(image, "nome_arquivo")
    cancel = vision.match_template(image, "cancelar")
    if name is None or cancel is None:
        return None
    # File names decide what is downloaded and nothing can confirm them: read carefully.
    with vision.accurate():
        return read_attachments(
            vision.read_region(image, (name.x - 560, name.y - 12, name.x + 260, cancel.y + 14))
        )


_INVOICE_NAME = re.compile(
    r"(?<![a-z])(?:nf|nfe|nfs|nfse|nfes|danfe|danfse)(?![a-z])|nota[\s_.-]*(?:fiscal|\d)"
)


def mentions_invoice(items: Sequence[Attachment]) -> bool:
    """Whether any description or file name of the Mega list refers to an invoice."""
    return any(
        _INVOICE_NAME.search(text.casefold()) for item in items for text in (item.descricao, item.nome)
    )


def export_rank(item: Attachment) -> int:
    """Order of export: 0 invoice, 1 payment slip, 2 anything else."""
    text = normalize(item.descricao + item.nome)
    if "boleto" in text:
        return 1
    if "fatura" in text:  # an invoice statement, not the invoice itself
        return 2
    return 0 if mentions_invoice([item]) else 2


def _export_items(
    screen: RemoteScreen, downloads: DownloadCollector, items: Sequence[Attachment],
    measurement: Measurement, folder: Path, step,
) -> None:
    for item in items:
        saved, remote = _export(screen, downloads, item, folder, measurement.medicao)
        measurement.arquivos.append(saved.name)
        measurement.remotos[saved.name] = remote
        _write_manifest(folder, measurement, complete=False)
        runlog.event("download:salvo", arquivo=saved.name, pasta=str(saved.parent))
        print(f"    baixado: {saved.name}")
        step("exportado")
        screen.wait_stable(settle_seconds=0.3)


def _finish_export(screen: RemoteScreen, measurement: Measurement, folder: Path, skipped=None) -> None:
    _close_attachments(screen)
    measurement.situacao = "baixado" if measurement.arquivos else "sem_anexo"
    _write_manifest(folder, measurement, complete=True, skipped=skipped)


def _key(item: Attachment) -> tuple[str, str]:
    return normalize(item.descricao), normalize(item.nome)


def _visible_attachments(screen: RemoteScreen) -> list[Attachment]:
    attachments = _attachment_list(screen.wait_stable())
    if attachments is None:
        raise ScreenError("Não reconheci a janela de Anexos.")
    return attachments


def _export_attachments(
    screen: RemoteScreen, downloads: DownloadCollector, measurement: Measurement, folder: Path, step,
    sufficient=None,
) -> None:
    """Export every attachment, scrolling when the list is longer than the window."""

    def dialog(image):
        return vision.match_template(image, "nome_arquivo")

    _others_menu(screen, "n", 43, dialog, "janela de Anexos")
    visible = _visible_attachments(screen)
    image = screen.capture()
    column = dialog(image)
    if column is not None:
        # The window title names the branch (SPE) of this session.
        with vision.accurate():
            title = vision.read_region(
                image, (column.x - 520, column.y - 116, column.x + 220, column.y - 90)
            )
        measurement.filial = " ".join(box.text for box in sorted(title, key=lambda box: box.x))
    step("anexos")
    # A list long enough to scroll is not judged from its first rows.
    if len(visible) < _ROWS_THAT_MAY_SCROLL and not mentions_invoice(visible):
        _leave_out(screen, measurement, folder, visible, image)
        return
    _write_manifest(folder, measurement, complete=False)
    if sufficient is not None and len(visible) < _ROWS_THAT_MAY_SCROLL:
        # Invoice first, then the slip; the other attachments only when that is not enough.
        first = sorted((item for item in visible if export_rank(item) < 2), key=export_rank)
        rest = [item for item in visible if export_rank(item) == 2]
        _export_items(screen, downloads, first, measurement, folder, step)
        if first and rest:
            left = [item.nome for item in rest]
            _write_manifest(folder, measurement, complete=True, skipped=left)
            if sufficient(measurement, folder):
                runlog.event("anexos:suficientes", baixados=len(first), deixados=len(rest))
                print(f"    NF e boleto bastam; {len(rest)} anexo(s) não baixado(s)")
                _finish_export(screen, measurement, folder, skipped=left)
                return
        _export_items(screen, downloads, rest, measurement, folder, step)
        _finish_export(screen, measurement, folder)
        return
    done: Counter = Counter()
    previous: list[tuple[str, str]] = []
    for _ in range(30):
        shown: Counter = Counter()
        for item in visible:
            shown[_key(item)] += 1
            if shown[_key(item)] <= done[_key(item)]:
                continue
            saved, remote = _export(screen, downloads, item, folder, measurement.medicao)
            done[_key(item)] += 1
            measurement.arquivos.append(saved.name)
            measurement.remotos[saved.name] = remote
            _write_manifest(folder, measurement, complete=False)
            runlog.event("download:salvo", arquivo=saved.name, pasta=str(saved.parent))
            print(f"    baixado: {saved.name}")
            step("exportado")
            screen.wait_stable(settle_seconds=0.3)
        previous = [_key(item) for item in visible]
        if len(visible) < _ROWS_THAT_MAY_SCROLL:
            break
        screen.click(visible[-1].x, visible[-1].y)
        for _ in range(len(visible) - 1):
            screen.press("ArrowDown")
        visible = _visible_attachments(screen)
        if [_key(item) for item in visible] == previous:
            break
    else:
        raise ScreenError("A lista de anexos não terminou; confira esta medição à mão.")
    screen.go("cancelar", lambda: _template(screen, "cancelar", "botão Cancelar"))
    _absent(screen, "nome_arquivo", "fechamento de Anexos")
    screen.wait_stable()
    measurement.situacao = "baixado" if measurement.arquivos else "sem_anexo"
    _write_manifest(folder, measurement, complete=True)


def _close_attachments(screen: RemoteScreen) -> None:
    screen.go("cancelar", lambda: _template(screen, "cancelar", "botão Cancelar"))
    _absent(screen, "nome_arquivo", "fechamento de Anexos")
    screen.wait_stable()


def _leave_out(
    screen: RemoteScreen, measurement: Measurement, folder: Path,
    items: Sequence[Attachment], image: np.ndarray,
) -> None:
    """Export nothing; keep a picture of the attachment list as evidence."""
    evidence = folder / "evidencias"
    evidence.mkdir(parents=True, exist_ok=True)
    cv2.imencode(".png", image)[1].tofile(evidence / "sem_nf.png")
    _close_attachments(screen)
    measurement.situacao = "sem_nf"
    names = [f"{item.descricao}: {item.nome}" for item in items]
    _write_manifest(folder, measurement, complete=False, sem_nf=names or ["sem anexos"])


def _write_manifest(
    folder: Path, measurement: Measurement, *, complete: bool, sem_nf: list[str] | None = None,
    skipped: list[str] | None = None,
) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    data = {
        "contrato": measurement.contrato,
        "medicao": measurement.medicao,
        "fornecedor": measurement.fornecedor,
        "valor": measurement.valor,
        "data_pagamento": measurement.data_pagamento,
        "arquivos": measurement.arquivos,
        "remotos": measurement.remotos,
        "completo": complete,
    }
    if sem_nf:
        data["sem_nf"] = sem_nf
    if skipped:
        data["nao_baixados"] = skipped
    (folder / MANIFEST).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _downloaded_before(folder: Path) -> list[str] | None:
    try:
        data = json.loads((folder / MANIFEST).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    complete = data.get("completo") and all((folder / name).is_file() for name in data["arquivos"])
    return data["arquivos"] if complete else None


def _listed(items: Sequence[Attachment], name: str) -> Attachment | None:
    """The only row of the Anexos list that shows this saved file, possibly cut short."""
    full, stem = normalize(name), normalize(Path(name).stem)
    found = [
        item
        for item in items
        if (shown := normalize(item.nome)) in (full, stem)
        or (len(shown) >= 20 and full.startswith(shown))
    ]
    return found[0] if len(found) == 1 else None


def _bring_back(
    screen: RemoteScreen, downloads: DownloadCollector, measurement: Measurement, folder: Path,
    names: set[str], step,
) -> bool:
    """Save only these files to WebFile again; False when one is missing or has changed."""

    def dialog(image):
        return vision.match_template(image, "nome_arquivo")

    _others_menu(screen, "n", 43, dialog, "janela de Anexos")
    visible = _visible_attachments(screen)
    step("anexos")
    temporary = folder / "sessao"
    same = True
    for name in sorted(names):
        item = _listed(visible, name)
        if item is None:
            same = False
            break
        saved, remote = _export(screen, downloads, item, temporary, measurement.medicao)
        same = saved.read_bytes() == (folder / name).read_bytes()
        saved.unlink()
        if not same:
            break
        measurement.remotos[name] = remote
        runlog.event("webfile:de_volta", nome=name)
        print(f"    de volta ao WebFile: {name}")
        step("exportado")
        screen.wait_stable(settle_seconds=0.3)
    screen.go("cancelar", lambda: _template(screen, "cancelar", "botão Cancelar"))
    _absent(screen, "nome_arquivo", "fechamento de Anexos")
    screen.wait_stable()
    return same


def _reuse(
    screen: RemoteScreen, downloads: DownloadCollector, measurement: Measurement, folder: Path,
    needed, step,
) -> bool:
    """Take the files of an earlier run, when they still describe this table row.

    `needed(folder)` names the files Mega must receive again (WebFile is emptied at
    each login), or returns None when everything has to be exported again.
    """
    if _downloaded_before(folder) is None:
        return False
    data = json.loads((folder / MANIFEST).read_text(encoding="utf-8"))
    if (data["valor"], data["data_pagamento"]) != (measurement.valor, measurement.data_pagamento):
        return False
    names = needed(folder)
    if names is None:
        return False
    measurement.arquivos = list(data["arquivos"])
    measurement.remotos = dict(data.get("remotos", {}))
    if names and not _bring_back(screen, downloads, measurement, folder, names, step):
        measurement.arquivos, measurement.remotos = [], {}
        return False
    measurement.situacao = "baixado"
    _write_manifest(folder, measurement, complete=True)
    return True


def _set_aside(folder: Path) -> None:
    """Keep files of an incomplete or older download out of the way, without deleting them."""
    files = [item for item in folder.glob("*") if item.is_file() and item.name != MANIFEST]
    if not files:
        return
    target = folder / "anteriores" / f"{datetime.now():%Y%m%d-%H%M%S}"
    target.mkdir(parents=True, exist_ok=True)
    for item in files:
        item.rename(target / item.name)


def write_report(path: Path, measurements: Sequence[Measurement]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as target:
        writer = csv.writer(target, delimiter=";")
        writer.writerow(
            ["contrato", "medicao", "fornecedor", "valor", "data_pagamento", "situacao", "arquivos"]
        )
        for item in measurements:
            writer.writerow(
                [item.contrato, item.medicao, item.fornecedor, item.valor,
                 item.data_pagamento, item.situacao, " | ".join(item.arquivos)]
            )


def _next_row(screen: RemoteScreen, grid: Grid) -> bool:
    """Move one row down; False at the end of the list."""
    image = screen.capture()
    y = selected_y(image, grid)
    if y is None:
        raise ScreenError("Perdi a linha selecionada da tabela.")
    # Focus can be in the lower grid, so click the row again before moving down.
    screen.click(grid.inicio, y)
    screen.pause(0.6)

    def row(image):
        at = selected_y(image, grid)
        return None if at is None else image[at - 8 : at + 9, grid.contrato - 40 : grid.valor + 30]

    before = row(screen.capture())
    screen.press("ArrowDown")

    def changed(image):
        after = row(image)
        return None if after is None or np.array_equal(after, before) else True

    return screen.poll(changed, timeout_seconds=4) is not None


class _Restart(Exception):
    """The operator chose to go back and filter again; the walk starts from the first row."""


def _is_stop(exc: BaseException) -> bool:
    return getattr(exc, "category", None) == "stop"


def _why(exc: BaseException) -> str:
    text = str(exc).strip()
    return f"{type(exc).__name__}: {text}" if text else type(exc).__name__


class _FollowUp:
    """One Follow-Up pass as named steps: prepare (open, filter, read), then one step per row.

    Without `recover` an error propagates, as always. With it (the panel's persistent
    session) the operator chooses what to do at the failing step: try it again, skip the
    measurement, go back and filter again, or stop. `gate` is asked before each row, so a
    pause requested in the panel takes effect between measurements.
    """

    def __init__(
        self, screen, downloads, start, end, output, *, limit, step, accept, only, skip, needed,
        sufficient, recover, gate, new_period=None,
    ) -> None:
        self.screen, self.downloads, self.start, self.end = screen, downloads, start, end
        self.limit, self.step, self.accept, self.only, self.skip = limit, step, accept, only, skip
        self.needed, self.sufficient, self.recover, self.gate = needed, sufficient, recover, gate
        self.new_period, self.output = new_period, output
        self.folder_root = output / f"{start:%Y-%m-%d}_a_{end:%Y-%m-%d}"
        self.report: list[Measurement] = []
        self.seen: set[tuple[str, str]] = set()
        self.exported = 0
        self.current: Measurement | None = None

    # -- recovery ------------------------------------------------------
    def _ask(self, where: str, exc: BaseException, options: tuple[tuple[str, str], ...]) -> str:
        """The operator's choice, or "" to stop (and the error is raised again)."""
        if self.recover is None or _is_stop(exc):
            return ""
        runlog.error("etapa:falhou", exc, etapa_nome=where)
        try:
            self.screen.save_failure(where)
        except Exception:
            pass
        choice = self.recover(where, _why(exc), options)
        exc._handled = True  # the operator already decided; do not ask again further up
        return choice

    def _menu(self, head, tail):
        """Recovery options; changing the period is offered only when the panel can ask for it."""
        extra = (("periodo", "Mudar o período e filtrar de novo"),) if self.new_period else ()
        return (*head, *extra, *tail)

    def _change_period(self) -> bool:
        """Ask for another period; a new one starts a new batch (its own folder and reports)."""
        picked = self.new_period() if self.new_period else None
        if picked is None:
            return False
        self.start, self.end = picked
        self.folder_root = self.output / f"{self.start:%Y-%m-%d}_a_{self.end:%Y-%m-%d}"
        self.exported = 0
        runlog.event("periodo:mudou", inicio=str(self.start), fim=str(self.end), pasta=str(self.folder_root))
        return True

    # -- steps -----------------------------------------------------------
    def run(self) -> list[Measurement]:
        while True:
            try:
                grid = self._prepare()
                if grid is None:
                    return []
                return self._walk(grid)
            except _Restart:
                runlog.event("etapa:voltar", para="preparar")
                self.report, self.seen, self.current = [], set(), None
            except Exception as exc:
                if getattr(exc, "_handled", False):
                    raise
                choice = self._ask("preparar", exc, self._menu(
                    (("tentar", "Tentar esta etapa de novo"),), (("", "Parar"),)
                ))
                if choice == "periodo" and self._change_period():
                    pass
                elif choice != "tentar" and choice != "periodo":
                    raise
                runlog.event("etapa:repetir", etapa_nome="preparar")
                self.report, self.seen, self.current = [], set(), None

    def _prepare(self):
        """Open the module, filter, open the invoices tab and measure the grid; None if empty."""
        screen, step = self.screen, self.step
        _close_leftovers(screen)
        _open_module(screen)
        step("modulo")
        _apply_filters(screen, self.start, self.end)
        step("filtrado")

        if _read_grid(screen) is None:
            print("Nenhuma medição no período.")
            return None
        _show_invoices_tab(screen)
        step("notas_fiscais")
        # Opening the details can push the whole screen down, so measure the grid again.
        grid = _read_grid(screen)
        if grid is None:
            raise ScreenError("Não encontrei a tabela depois de abrir os Detalhes.")
        image = screen.capture()
        if vision.has_pending_approval_rows(image, *_grid_bounds(image, grid)):
            raise ScreenError("A tabela mostra medições em aprovação; o filtro Liberada não foi aplicado.")
        return grid

    def _walk(self, grid) -> list[Measurement]:
        screen, report = self.screen, self.report
        while len(report) < _MAX_ROWS:
            decision = self.gate("medicao") if self.gate is not None else ""
            if decision == "voltar":
                raise _Restart
            if decision == "periodo":
                if self._change_period():
                    raise _Restart
                continue
            try:
                if decision == "pular":
                    self._left_out()
                elif self._one(grid):
                    break
            except _Restart:
                raise
            except Exception as exc:
                choice = self._ask(
                    f"medicao {self.current.medicao}" if self.current else "ler a linha",
                    exc,
                    self._menu(
                        (
                            ("tentar", "Tentar esta medição de novo"),
                            ("pular", "Pular esta medição"),
                            ("voltar", "Voltar e filtrar de novo"),
                        ),
                        (("", "Parar"),),
                    ),
                )
                if choice == "voltar":
                    raise _Restart from exc
                if choice == "periodo":
                    if self._change_period():
                        raise _Restart from exc
                    self._forget_current()
                    continue
                if choice == "tentar":
                    runlog.event("medicao:repetir")
                    self._forget_current()
                    continue
                if choice != "pular":
                    raise
                runlog.event("medicao:pulada_apos_erro")
            if not _next_row(screen, grid):
                break
        print(f"Resumo em {self.folder_root / 'resumo.csv'}")
        return report

    def _forget_current(self) -> None:
        if self.current is not None and self.current in self.report:
            self.report.remove(self.current)
            self.seen.discard(self.current.key)
        self.current = None

    def _left_out(self) -> None:
        """The operator skipped this row from the pause menu: read it and mark it ignored."""
        image = self.screen.wait_stable(settle_seconds=0.8)
        grid = _read_grid(self.screen)
        y = selected_y(image, grid) if grid is not None else None
        if y is None:
            raise ScreenError("Perdi a linha selecionada da tabela.")
        measurement = read_selected_row(image, grid, y)
        if measurement.key not in self.seen:
            self.seen.add(measurement.key)
            measurement.situacao = "ignorada"
            self.report.append(measurement)
            write_report(self.folder_root / "resumo.csv", self.report)
        runlog.event("medicao:pulada_pelo_operador", medicao=measurement.medicao)

    def _one(self, grid) -> bool:
        """Export one row; True when the walk is over."""
        screen, step, report, seen = self.screen, self.step, self.report, self.seen
        image = screen.wait_stable(settle_seconds=0.8)
        y = selected_y(image, grid)
        if y is None:
            raise ScreenError("Perdi a linha selecionada da tabela.")
        measurement = read_selected_row(image, grid, y)
        if measurement.key in seen:
            return True
        seen.add(measurement.key)
        report.append(measurement)
        self.current = measurement
        runlog.set_context(medicao=measurement.medicao, contrato=measurement.contrato)
        runlog.event("medicao:inicio", fornecedor=measurement.fornecedor, situacao=measurement.situacao)
        print(f"Contrato {measurement.contrato}, medição {measurement.medicao}: {measurement.fornecedor}")

        folder = self.folder_root / safe_file_name(
            f"contrato_{measurement.contrato}_medicao_{measurement.medicao}"
        )
        try:
            billed = invoice_state(image)
            if billed is None:
                raise ScreenError("A aba Notas Fiscais não está visível; não vou presumir que está vazia.")
            if billed:
                measurement.situacao = "ja_tem_nota"
            elif measurement.medicao in self.skip or self.only not in (None, measurement.medicao):
                measurement.situacao = "ignorada"
            elif self.accept is None and (previous := _downloaded_before(folder)) is not None:
                measurement.situacao = "baixado" if previous else "sem_anexo"
                measurement.arquivos = previous
            elif self.needed is not None and _reuse(
                screen, self.downloads, measurement, folder, self.needed, step
            ):
                runlog.event("anexos:reaproveitados")
                print("    anexos de uma execução anterior reaproveitados")
            else:
                _set_aside(folder)
                _export_attachments(screen, self.downloads, measurement, folder, step, self.sufficient)
                if measurement.situacao != "sem_nf":
                    self.exported += 1
        except Exception:
            measurement.situacao = "erro"
            raise
        finally:
            write_report(self.folder_root / "resumo.csv", report)
        runlog.event("medicao:situacao_final", situacao=measurement.situacao)
        print(f"    {measurement.situacao}")
        step(f"medicao_{measurement.medicao}")
        self.current = None
        if self.limit is not None and self.exported >= self.limit:
            return True
        if self.accept is not None:
            if measurement.situacao in ("baixado", "sem_anexo") and self.accept(measurement, folder):
                return True
            if self.only == measurement.medicao:
                return True
        return False


def run_follow_up(
    screen: RemoteScreen,
    downloads: DownloadCollector,
    start: date,
    end: date,
    output: Path,
    *,
    limit: int | None = None,
    step=lambda name: None,
    accept=None,
    only: str | None = None,
    skip: frozenset[str] = frozenset(),
    needed=None,
    sufficient=None,
    recover=None,
    gate=None,
    new_period=None,
) -> list[Measurement]:
    """Walk every filtered row with the arrow key; `limit` counts exported measurements.

    With `accept(measurement, folder)` the walk stops at the first one accepted, and
    candidates are exported again unless `needed` allows reusing an earlier download.
    `only` restricts the export to one measurement number; `skip` leaves some out.
    A measurement with no invoice among its attachment names is left out and does not
    use up `limit`.

    `recover(where, reason, options)` and `gate(where)` let the operator steer a
    persistent session: see `_FollowUp`. Both are optional; without them nothing changes.
    """
    return _FollowUp(
        screen, downloads, start, end, output, limit=limit, step=step, accept=accept, only=only,
        skip=skip, needed=needed, sufficient=sufficient, recover=recover, gate=gate,
        new_period=new_period,
    ).run()
