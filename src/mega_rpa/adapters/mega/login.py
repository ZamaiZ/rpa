"""Orion portal login, MegaERP launch and Mega XT login inside the remote screen.

Each password is submitted at most once per run, so a wrong value cannot lock the
account. CAPTCHA is never automated: the operator solves it in the visible window.
"""

from __future__ import annotations

import re
import time
from difflib import SequenceMatcher

from playwright.sync_api import Locator, Page

from ...browser.session import BrowserSession
from ...credentials import Login
from ...errors import ScreenError
from ...observability import runlog
from . import vision
from .screen import RemoteScreen


# Mega XT form, as offsets above the "Autenticar" button (canvas pixels, 1360 wide).
_USER_OFFSET = 95
_PASSWORD_OFFSET = 47


def _remote_page(session: BrowserSession) -> Page | None:
    return next((page for page in session.pages if RemoteScreen.is_present(page)), None)


def _single_visible(locator: Locator) -> Locator | None:
    visible = [locator.nth(i) for i in range(locator.count()) if locator.nth(i).is_visible()]
    return visible[0] if len(visible) == 1 else None


def portal_login(
    session: BrowserSession, url: str, login: Login, *, timeout_seconds: int = 300
) -> RemoteScreen:
    """Open Orion, sign in when asked, and wait for the remote desktop canvas."""
    page = session.open(url)
    submitted = False
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        remote = _remote_page(session)
        if remote is not None:
            remote.bring_to_front()
            return RemoteScreen(remote)
        if not submitted:
            for candidate in session.pages:
                try:
                    password = _single_visible(candidate.locator('input[type="password"]'))
                    if password is None:
                        continue
                    user = _single_visible(
                        candidate.locator('input:not([type]), input[type="text"], input[type="email"]')
                    )
                    button = _single_visible(
                        candidate.get_by_role("button", name=re.compile(r"^\s*entrar\s*$", re.IGNORECASE))
                    )
                    if user is None or button is None:
                        continue
                    user.fill(login.user)
                    password.fill(login.password)
                    submitted = True
                    runlog.event("login:portal_preenchido_e_enviado", url=str(session.page.url).split("?")[0])
                    button.click()
                    runlog.event("captcha:aguardando", timeout_s=timeout_seconds)
                    # "\a" rings the terminal bell so the operator comes to solve the CAPTCHA.
                    print(
                        "\aLogin do portal Orion enviado. RESOLVA O CAPTCHA na janela do navegador "
                        f"(aguardo até {timeout_seconds // 60} minutos)."
                    )
                except Exception as exc:
                    # Never print the exception text: it can echo the filled value.
                    raise ScreenError(
                        f"Falha no formulário do portal Orion ({exc.__class__.__name__})."
                    ) from None
                break
        session.page.wait_for_timeout(1_000)
    runlog.event("login:portal_timeout", level="ERRO", segundos=timeout_seconds)
    raise ScreenError(
        f"A área remota não abriu em {timeout_seconds} segundos. O login não será repetido."
    )


def _is_mega_home(boxes: list[vision.Box]) -> bool:
    """Whether the Mega welcome screen is showing.

    "Bem-vindo" is not enough: Windows shows "Bem-vindo(a)" while the remote
    profile loads, before the Remote App panel appears.
    """
    return any("gestaoempresarial" in vision.normalize(box.text) for box in boxes)


def _is_mega_open(screen: RemoteScreen, boxes: list[vision.Box]) -> bool:
    """Home screen, or any module of a resumed session (the side bar keeps the star icon)."""
    if _is_mega_home(boxes):
        return True
    try:
        vision.find_icon(screen.capture(), "favoritos")
    except ScreenError:
        return False
    return True


def launch_mega(screen: RemoteScreen, *, timeout_seconds: int = 180) -> None:
    """Start MegaERP from the Remote App panel, unless it is already open.

    The panel entry is clicked at most once, so a slow start cannot open two
    instances. The taskbar also reads "Mega ERP", so the entry is only accepted
    right above "Logoff".
    """
    clicked = False
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        boxes = screen.read()
        if vision.match_text(boxes, "Autenticar") or _is_mega_open(screen, boxes):
            return
        if not clicked:
            entries = [
                entry
                for logoff in vision.match_text(boxes, "Logoff")
                for entry in vision.match_text(boxes, "MegaERP")
                if abs(entry.x - logoff.x) < 80 and 0 < logoff.y - entry.y < 80
            ]
            if len(entries) == 1:
                screen.wait_stable()
                screen.go("remoteapp_megaerp", lambda: entries[0])
                clicked = True
                runlog.event("login:megaerp_clicado")
                print("MegaERP aberto no painel Remote App; aguardando o carregamento.")
        screen.pause(1)
    raise ScreenError(
        "O Mega não abriu depois do clique em MegaERP. O clique não será repetido."
        if clicked
        else "O painel Remote App com o item MegaERP não apareceu."
    )


def _shows_user(boxes: list[vision.Box], x: int, y: int, user: str) -> bool:
    """Whether the user name is readable inside the user field."""
    wanted = vision.normalize(user)
    return any(
        SequenceMatcher(None, wanted, vision.normalize(box.text)).ratio() >= 0.75
        for box in boxes
        if abs(box.y - y) <= 15 and abs(box.x - x) <= 160
    )


def _session_question(screen: RemoteScreen, boxes: list[vision.Box]) -> bool:
    """Mega sometimes asks, after Autenticar, whether to continue an open session: answer Sim.

    Only a Sim/Não pair on one row that talks about a session is clicked.
    """
    flat = vision.normalize(" ".join(box.text for box in boxes))
    if not any(word in flat for word in ("sessao", "conectado", "logado", "jaaberta")):
        return False
    for yes in vision.match_text(boxes, "Sim"):
        near = [box for box in boxes if abs(box.y - yes.y) <= 8 and 0 < abs(box.x - yes.x) <= 250]
        if vision.match_text(near, "Não"):
            runlog.event("login:sessao_aberta_sim", x=yes.x, y=yes.y)
            screen.click_box(yes)
            screen.pause(1)
            return True
    return False


def mega_login(screen: RemoteScreen, login: Login, *, timeout_seconds: int = 120) -> None:
    """Sign in to Mega XT inside the canvas, unless the menu is already open."""
    deadline = time.monotonic() + timeout_seconds
    while True:
        boxes = screen.read()
        buttons = vision.match_text(boxes, "Autenticar")
        if len(buttons) == 1:
            break
        if _is_mega_open(screen, boxes):
            runlog.event("login:mega_ja_autenticado")
            print("Mega já autenticado.")
            return
        if time.monotonic() >= deadline:
            raise ScreenError("A tela de login do Mega não apareceu.")
        screen.pause(1)

    screen.wait_stable()
    button = buttons[0]
    boxes = screen.read()

    def field(placeholder: str, offset: int) -> tuple[int, int]:
        # The placeholder disappears when the field is already filled.
        found = [box for box in vision.match_text(boxes, placeholder) if 0 < button.y - box.y < 130]
        return (found[0].x, found[0].y) if len(found) == 1 else (button.x, button.y - offset)

    def fill(name: str, point: tuple[int, int], value: str, *, secret: bool = False) -> None:
        runlog.event("login:preencher", campo=name, ponto=point, secreto=secret)
        screen.go(name, lambda: point)
        screen.press("Control+A")
        screen.press("Delete")
        screen.type_text(value, secret=secret)
        screen.pause(0.5)

    user_point = field("Usuário", _USER_OFFSET)
    fill("mega_user", user_point, login.user)
    if not _shows_user(screen.read(), button.x, user_point[1], login.user):
        raise ScreenError(
            "Não confirmei o usuário no campo do Mega; a senha não foi digitada."
        )
    # Tab carries the focus to the password: a click that misses would leave it in the user
    # field, and a select-all + Delete there erased the user name. The password field of a
    # fresh form is empty, so nothing is cleared before typing.
    screen.press("Tab")
    runlog.event("login:preencher", campo="mega_senha", ponto=None, secreto=True)
    screen.type_text(login.password, secret=True)
    screen.pause(0.5)
    if not _shows_user(screen.read(), button.x, user_point[1], login.user):
        raise ScreenError(
            "O usuário sumiu do campo do Mega depois de digitar a senha; não enviei o login."
        )
    screen.go("mega_autenticar", lambda: button)
    runlog.event("login:mega_enviado")
    print("Login do Mega enviado.")
    deadline = time.monotonic() + timeout_seconds
    while True:
        boxes = screen.read()
        if _is_mega_home(boxes):
            break
        if _session_question(screen, boxes):
            continue
        if time.monotonic() >= deadline:
            raise ScreenError("O Mega não abriu depois do login. O login não será repetido.")
        screen.pause(1)
    screen.wait_stable()
    screen.focus_mega()
