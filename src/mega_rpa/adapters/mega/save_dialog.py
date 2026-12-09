"""Drive the Windows "Salvar como" dialog by clicking, as a person does.

The server blocks UNC paths typed in the address bar, so the way to the transfer
folder is: Rede, tsclient, WebFile, one folder per measurement, Salvar.
Positions are relative to the dialog title, which keeps working if the window moves.
"""

from __future__ import annotations

import time

from ...observability import runlog
from ...errors import ScreenError
from . import vision
from .screen import RemoteScreen
from .vision import Box, match_text, normalize


# left, top, right, bottom, relative to the centre of the "Salvar como" title
_ADDRESS = (30, 22, 350, 50)
_TOOLBAR = (-60, 60, 150, 90)
_SIDEBAR = (-55, 90, 95, 350)
_CONTENT = (100, 90, 600, 350)
_BUTTON = (385, 416, 505, 448)


class SaveDenied(ScreenError):
    """The server refused to write the file in WebFile."""


_DENIED = ("cannotcreatefile", "acessonegado", "accessisdenied")


def denial(boxes: list[Box]) -> str | None:
    """Text of a "cannot create file, access denied" window, when one is on screen."""
    lines = sorted(boxes, key=lambda box: (box.y, box.x))
    for box in lines:
        if any(word in normalize(box.text) for word in _DENIED):
            # Only the lines of the window itself, which share the left edge.
            near = [
                other
                for other in lines
                if abs(other.y - box.y) <= 30
                and abs((other.x - other.width // 2) - (box.x - box.width // 2)) <= 12
            ]
            return " ".join(other.text for other in near)
    return None


def dismiss_denial(screen: RemoteScreen) -> None:
    """Close the refusal and a Save dialog left behind it; the Anexos window stays."""
    image = screen.capture()
    with vision.accurate():
        boxes = vision.read_screen(image)
    if denial(boxes) is not None:
        # The refusal has one button, the default one: Enter, never a click found by vision.
        screen.press("Enter")
        screen.wait_stable(settle_seconds=0.3)
    for _ in range(3):
        if _closed(screen.capture()):
            return
        screen.press("Escape")
        screen.wait_stable(settle_seconds=0.5)
    raise ScreenError("Não consegui fechar o Salvar como; feche no navegador e tente de novo.")


def folder_name(medicao: str) -> str:
    return f"medicao_{medicao}"


def _read(image, title: Box, area: tuple[int, int, int, int]) -> list[Box]:
    left, top, right, bottom = area
    return vision.read_region(image, (title.x + left, title.y + top, title.x + right, title.y + bottom))


def _first(boxes: list[Box], accept) -> Box | None:
    return next((box for box in boxes if accept(normalize(box.text))), None)


def _seek(image, title: Box, area: tuple[int, int, int, int], accept) -> Box | None:
    return vision.confirm(lambda: _first(_read(image, title, area), accept))


def _title(screen: RemoteScreen) -> Box:
    return screen.wait_for(
        lambda image: vision.match_template(image, "salvar_como"),
        "janela Salvar como",
        timeout_seconds=20,
    )


def _create_folder(screen: RemoteScreen, title: Box, name: str) -> None:
    def find() -> Box:
        button = _seek(screen.capture(), title, _TOOLBAR, lambda text: "novapasta" in text)
        if button is None:
            raise ScreenError("Não encontrei o botão Nova pasta.")
        return button

    screen.go("salvar_nova_pasta", find)
    # Type only once the new item is waiting for its name; otherwise Enter would save.
    screen.wait_for(
        lambda image: _seek(image, title, _CONTENT, lambda text: "novapasta" in text),
        "campo de nome da pasta nova",
        timeout_seconds=20,
    )
    screen.type_text(name)
    screen.press("Enter")


def open_folder(screen: RemoteScreen, medicao: str, *, locate=None, create: bool = True) -> Box:
    """Walk to WebFile\\medicao_N and return the dialog title position.

    `locate(screen)` finds another file dialog with the same layout, such as "Abrir".
    """
    name = folder_name(medicao)
    created = network_clicked = False
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        screen.wait_stable(settle_seconds=0.7)
        title = (locate or _title)(screen)
        image = screen.capture()
        def address() -> str:
            return normalize(" ".join(box.text for box in _read(image, title, _ADDRESS)))

        def known() -> str:
            text = address()
            return text if medicao in text or "webfile" in text else ""

        where = vision.confirm(known) or address()
        if medicao in where:
            return title
        if "webfile" in where:
            folder = _seek(image, title, _CONTENT, lambda text: text.endswith(medicao) and "dica" in text)
            if folder is not None:
                screen.double_click(folder.x, folder.y)  # varies per measurement: always from OCR
            elif not create:
                raise ScreenError(f"A pasta {name} não está em WebFile; os anexos não ficaram no servidor.")
            elif not created:
                _create_folder(screen, title, name)
                created = True
            continue
        share = _seek(image, title, _CONTENT, lambda text: "webfile" in text)
        computer = None if share else _seek(image, title, _CONTENT, lambda text: text == "tsclient")
        if share is not None:
            screen.go("salvar_webfile", lambda: share, double=True)
        elif computer is not None:
            screen.go("salvar_tsclient", lambda: computer, double=True)
            # Do not click it again while the network list loads: wait for WebFile to show.
            opened = screen.poll(
                lambda image: _seek(image, title, _CONTENT, lambda text: "webfile" in text),
                timeout_seconds=12,
            )
            runlog.event("salvar:tsclient_aberto", abriu=opened is not None)
        elif not network_clicked:
            def find_network() -> Box:
                network = _seek(image, title, _SIDEBAR, lambda text: text == "rede")
                if network is None:
                    raise ScreenError("Não encontrei Rede na lateral do Salvar como.")
                return network

            screen.go("salvar_rede", find_network)
            network_clicked = True
        else:
            # The network list can take a while to show tsclient.
            screen.pause(1)
    raise ScreenError(f"Não consegui chegar em Rede > tsclient > WebFile > {name}.")


def _closed(image) -> bool | None:
    open_dialog = any(vision.match_template(image, name) for name in ("salvar_como", "campo_nome"))
    return None if open_dialog else True


def _prefix_name(screen: RemoteScreen, prefix: str) -> None:
    label = screen.wait_for(
        lambda image: vision.match_template(image, "campo_nome"), "campo Nome", timeout_seconds=10
    )
    screen.go("salvar_nome", lambda: (label.x + 150, label.y))
    screen.press("Home")
    screen.type_text(prefix)


def save_into_webfile(screen: RemoteScreen, medicao: str, *, prefix: str = "") -> None:
    """Save the suggested file name inside the measurement folder of WebFile.

    A `prefix` gives the copy a new name when the server refuses the suggested one.
    """
    title = open_folder(screen, medicao)
    kept = [box.text for box in _read(screen.capture(), title, _CONTENT)]
    # Evidence of whether earlier files stay in WebFile, which attaching them relies on.
    runlog.event("webfile:antes_de_salvar", itens=kept)
    print(f"    em WebFile antes de salvar: {' | '.join(kept) or 'nada'}")
    button = screen.wait_for(
        lambda image: _seek(image, title, _BUTTON, lambda text: text == "salvar"),
        "botão Salvar",
        timeout_seconds=20,
    )
    if prefix:
        _prefix_name(screen, prefix)
    screen.go("salvar_salvar", lambda: button)
    if screen.poll(_closed, timeout_seconds=6) is not None:
        return
    with vision.accurate():
        boxes = vision.read_screen(screen.capture())
    # The same attachment saved by an earlier attempt: replace that transfer copy.
    yes = match_text(boxes, "Sim")
    if len(yes) == 1 and any("substitu" in normalize(box.text) for box in boxes):
        screen.go("salvar_substituir_sim", lambda: yes[0])
        screen.wait_for(_closed, "fechamento do Salvar como", timeout_seconds=30)
        return
    refused = denial(boxes)
    if refused:
        raise SaveDenied(refused)
    message = " ".join(
        box.text
        for box in boxes
        if any(word in normalize(box.text) for word in ("acesso", "valido", "desativado", "negado"))
    )
    raise ScreenError(f"O Salvar como não fechou. Aviso na tela: {message or 'não identificado'}")
