"""See and operate the TSplus HTML5 canvas that carries the Mega session."""

from __future__ import annotations

import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from playwright.sync_api import Page

from ...errors import ScreenError
from ...observability import runlog
from . import overlay, vision
from .actionlog import ActionLog
from .coords import CoordMap


CANVAS = "#JWTS_myCanvas"
_POLL_MS = 120
_PATH_STEPS = 4


def _caller(depth: int = 2) -> str:
    """module.function that asked for an action, so the log says why a click or pause happened."""
    try:
        frame = sys._getframe(depth)
        return f"{frame.f_globals.get('__name__', '?').rsplit('.', 1)[-1]}.{frame.f_code.co_name}"
    except ValueError:
        return "?"


class RemoteScreen:
    """All coordinates are canvas pixels, the same ones the screenshots use."""

    def __init__(
        self,
        page: Page,
        *,
        coords: CoordMap | None = None,
        actions: ActionLog | None = None,
        show_actions: bool = True,
    ) -> None:
        self.page = page
        self.coords = coords if coords is not None else CoordMap()
        self.actions = actions if actions is not None else ActionLog()
        self.show_actions = show_actions
        # After each click, compare the screen before and after: no visible change often means a miss.
        self.verify_clicks = True
        self._pos: tuple[int, int] | None = None
        self._size_checked = False
        self._focused = False
        self.stage = ""  # current step, for the evidence file names
        # Folder for one screenshot per action (click, text, key); None = off.
        self.shots_dir: Path | None = None
        self._shot_n = 0
        self._writer = ThreadPoolExecutor(max_workers=1)

    def evidence(self, kind: str, label: str, point: tuple[int, int] | None = None) -> None:
        """Save the screen after an action, with the click point circled; PNG is written off-thread."""
        if self.shots_dir is None:
            return
        image = self._safe_capture()
        if image is None:
            return
        if self._shot_n == 0 and self.shots_dir.is_dir():  # a resume keeps numbering in the same folder
            self._shot_n = sum(1 for _ in self.shots_dir.glob("*.png"))
        self._shot_n += 1
        safe = re.sub(r"[^\w.,-]+", "_", label)[:50]
        name = f"{self._shot_n:03d}-{self.stage or 'sem-etapa'}-{kind}-{safe}" + (f"-{point[0]}x{point[1]}" if point else "") + ".png"
        path = self.shots_dir / name

        def write() -> None:
            import cv2

            frame = image.copy()
            if point:
                cv2.circle(frame, point, 14, (0, 0, 255), 2)
            path.parent.mkdir(parents=True, exist_ok=True)
            cv2.imwrite(str(path), frame)

        self._writer.submit(write)

    @staticmethod
    def is_present(page: Page) -> bool:
        if page.is_closed():
            return False
        try:
            return page.locator(CANVAS).is_visible()
        except Exception:
            # The page can navigate while we look at it.
            return False

    def _require_canvas(self):
        if not self.is_present(self.page):
            raise ScreenError("A área remota não está mais visível; a sessão pode ter sido encerrada.")
        return self.page.locator(CANVAS)

    def capture(self) -> np.ndarray:
        started = time.monotonic()
        canvas = self._require_canvas()
        # The action overlay sits on top of the canvas and would be read as screen text.
        overlay.hide(self.page)
        try:
            image = vision.decode_png(canvas.screenshot(scale="css"))
        finally:
            overlay.unhide(self.page)
        elapsed = time.monotonic() - started
        runlog.account("captura", elapsed)
        runlog.event("captura", ms=round(elapsed * 1000), imagem=f"{image.shape[1]}x{image.shape[0]}")
        return image

    def read(self) -> list[vision.Box]:
        """OCR of the whole screen. Slow (seconds); prefer templates and regions."""
        return vision.read_text(self.capture())

    def size(self) -> tuple[int, int]:
        bounds = self._require_canvas().bounding_box()
        if bounds is None:
            raise ScreenError("A área remota não está mais visível.")
        return round(bounds["width"]), round(bounds["height"])

    def click(self, x: int, y: int, *, target: str = "", source: str = "visao", expect_change: bool = True) -> None:
        started = time.monotonic()
        caller = _caller()
        bounds = self._require_canvas().bounding_box()
        if bounds is None or not (0 <= x < bounds["width"] and 0 <= y < bounds["height"]):
            raise ScreenError("O ponto do clique está fora da área remota.")
        start = self._pos
        runlog.event("clique:coordenadas", alvo=target or f"{x},{y}", canvas_xy=[x, y],
                     pagina_xy=[round(bounds["x"] + x, 1), round(bounds["y"] + y, 1)],
                     origem_canvas=[round(bounds["x"], 1), round(bounds["y"], 1)],
                     tamanho_canvas=[round(bounds["width"]), round(bounds["height"])], mouse_antes=start,
                     por=caller)
        # Known targets (source "mapa") are not judged: the capture pair costs ~0.5 s per click.
        before = self._safe_capture() if self.verify_clicks and source != "mapa" else None
        # TSplus tracks the pointer position, so walk there and move before pressing.
        self._move_path(bounds, start, (x, y))
        self.page.wait_for_timeout(60)
        if self.show_actions:
            overlay.show(self.page, bounds["x"] + x, bounds["y"] + y, target or f"{x},{y}",
                         "click" if source == "mapa" else "learn")
        self.page.mouse.down()
        self.page.wait_for_timeout(50)
        self.page.mouse.up()
        runlog.event("mouse:down_up", canvas_xy=[x, y])
        self._pos = (x, y)
        if before is not None:
            self._judge_click(before, x, y, target or f"{x},{y}", source, expect_change, caller)
        self.evidence("clique", f"{caller}-{target or 'xy'}-{source}", (x, y))
        self.actions.add(kind="clique", target=target or f"{x},{y}", source=source,
                         ms=round((time.monotonic() - started) * 1000), start=start, end=(x, y))
        runlog.account("acao", time.monotonic() - started)
        runlog.event("clique", alvo=target or f"{x},{y}", fonte=source, x=x, y=y, de=start,
                     ms=round((time.monotonic() - started) * 1000))

    def _safe_capture(self):
        try:
            return self.capture()
        except Exception:
            return None

    def _judge_click(self, before, x: int, y: int, target: str, source: str,
                     expect_change: bool = True, caller: str = "") -> None:
        """Log whether the click changed the screen: around the point and overall."""
        self.page.wait_for_timeout(150)
        after = self._safe_capture()
        if after is None or after.shape != before.shape:
            runlog.event("clique:resultado", alvo=target, veredito="indeterminado", motivo="sem captura comparável")
            return
        diff = np.any(after != before, axis=2)
        near = diff[max(0, y - 40): y + 41, max(0, x - 80): x + 81]
        near_pct = float(near.mean()) * 100
        whole_pct = float(diff.mean()) * 100
        if near_pct >= 0.5 or whole_pct >= 0.2:
            verdict = "efeito_visivel"
        else:
            verdict = "sem_efeito_visivel"
        quiet = verdict == "efeito_visivel" or not expect_change  # focus clicks may change nothing
        runlog.event("clique:resultado", level="INFO" if quiet else "WARN",
                     alvo=target, fonte=source, canvas_xy=[x, y], veredito=verdict, por=caller,
                     esperava_mudanca=expect_change,
                     mudou_perto_pct=round(near_pct, 2), mudou_tela_pct=round(whole_pct, 2))
        runlog.account("verificacao_clique", 0.3)

    def _move_path(self, bounds, start, end) -> None:
        if start is None:
            runlog.event("mouse:mover", caminho=[list(end)], direto=True)
            self.page.mouse.move(bounds["x"] + end[0], bounds["y"] + end[1])
            return
        path = []
        for step in range(1, _PATH_STEPS + 1):
            t = step / _PATH_STEPS
            point = (round(start[0] + (end[0] - start[0]) * t), round(start[1] + (end[1] - start[1]) * t))
            path.append(list(point))
            self.page.mouse.move(bounds["x"] + start[0] + (end[0] - start[0]) * t,
                                 bounds["y"] + start[1] + (end[1] - start[1]) * t)
        runlog.event("mouse:mover", de=list(start), para=list(end), caminho=path)

    def go(self, target: str, fallback=None, *, double: bool = False) -> None:
        """Click a calibrated target without looking at the screen.

        When the target is not calibrated yet, `fallback()` must return a vision.Box or (x, y);
        its position is clicked and saved for the next time. Without a fallback this stops.
        """
        size = self.size()
        if not self._size_checked:
            self.coords.require_size(size)
            self._size_checked = True
        point = self.coords.get(size, target)
        runlog.event("go", alvo=target, tela=f"{size[0]}x{size[1]}", calibrado=point is not None,
                     duplo=double, ponto=point)
        if point is not None:
            self.click(point[0], point[1], target=target, source="mapa")
            if double:
                self._second_click()
            return
        if fallback is None:
            raise ScreenError(f"O alvo '{target}' não está calibrado para {size[0]}x{size[1]}.")
        found = fallback()
        x, y = (found.x, found.y) if hasattr(found, "x") else found
        runlog.event("calibrar", alvo=target, x=x, y=y, tela=f"{size[0]}x{size[1]}")
        self.coords.set(size, target, x, y)
        self.click(x, y, target=target, source="visao")
        if double:
            self._second_click()

    def _second_click(self) -> None:
        runlog.event("segundo_clique", canvas_xy=list(self._pos) if self._pos else None)
        self.page.wait_for_timeout(60)
        self.page.mouse.down(click_count=2)
        self.page.wait_for_timeout(50)
        self.page.mouse.up(click_count=2)

    def double_click(self, x: int, y: int) -> None:
        runlog.event("duplo_clique", canvas_xy=[x, y])
        self.click(x, y, target="duplo-clique", source="mapa")  # the new list loads after any verdict
        self.page.wait_for_timeout(60)
        self.page.mouse.down(click_count=2)
        self.page.wait_for_timeout(50)
        self.page.mouse.up(click_count=2)

    def click_box(self, box: vision.Box) -> None:
        self.click(box.x, box.y)

    def type_text(self, text: str, *, secret: bool = False) -> None:
        self._require_canvas()
        started = time.monotonic()
        try:
            self._type(text)
        finally:
            if self.show_actions and self._pos is not None:
                bounds = self._require_canvas().bounding_box()
                if bounds is not None:
                    overlay.show(self.page, bounds["x"] + self._pos[0], bounds["y"] + self._pos[1],
                                 f"digitando ({len(text)} car.)", "type")
            self.actions.add(kind="digitar", target="texto", source="mapa",
                             ms=round((time.monotonic() - started) * 1000), caracteres=len(text))
            runlog.account("acao", time.monotonic() - started)
            self.evidence("digitar", f"{_caller(2)}-{len(text)}car")
            runlog.event("digitar", texto="***" if secret else text, caracteres=len(text),
                         ms=round((time.monotonic() - started) * 1000))

    def _type(self, text: str) -> None:
        if text.isascii():
            self.page.keyboard.type(text, delay=15)
            return
        # For "À" or "ó" keyboard.type sends no key at all, and the canvas only hears keys.
        browser = self.page.context.new_cdp_session(self.page)
        try:
            for char in text:
                if char.isascii():
                    self.page.keyboard.type(char)
                else:
                    event = {"key": char, "text": char, "unmodifiedText": char}
                    browser.send("Input.dispatchKeyEvent", {"type": "keyDown", **event})
                    browser.send("Input.dispatchKeyEvent", {"type": "keyUp", "key": char})
                self.page.wait_for_timeout(35)
        finally:
            browser.detach()

    def press(self, key: str) -> None:
        self._require_canvas()
        started = time.monotonic()
        self.page.keyboard.press(key, delay=20)
        self.actions.add(kind="tecla", target=key, source="mapa", ms=round((time.monotonic() - started) * 1000))
        runlog.account("acao", time.monotonic() - started)
        runlog.event("tecla", tecla=key, ms=round((time.monotonic() - started) * 1000), por=_caller())
        self.evidence("tecla", f"{_caller(2)}-{key}")

    def scroll(self, x: int, y: int, amount: int) -> None:
        """Turn the mouse wheel over a point; a positive amount goes down."""
        bounds = self._require_canvas().bounding_box()
        if bounds is None:
            raise ScreenError("A área remota não está mais visível.")
        runlog.event("rolar", canvas_xy=[x, y], pagina_xy=[round(bounds["x"] + x, 1), round(bounds["y"] + y, 1)],
                     quantidade=amount)
        self._pos = (x, y)
        self.page.mouse.move(bounds["x"] + x, bounds["y"] + y)
        self.page.wait_for_timeout(60)
        self.page.mouse.wheel(0, amount)

    def pause(self, seconds: float) -> None:
        runlog.event("pausa", segundos=seconds, por=_caller())
        runlog.account("pausa", seconds)
        self.page.wait_for_timeout(int(seconds * 1000))

    def poll(self, check, *, timeout_seconds: float):
        """Call check(image) every quarter second; return its first non-None result or None."""
        started = time.monotonic()
        deadline = started + timeout_seconds
        reads = 0
        while True:
            result = check(self.capture())
            reads += 1
            if result is not None and result is not False:
                elapsed = time.monotonic() - started
                runlog.account("espera", elapsed)
                runlog.event("espera:ok", leituras=reads, segundos=round(elapsed, 2), limite_s=timeout_seconds)
                return result
            if time.monotonic() >= deadline:
                elapsed = time.monotonic() - started
                runlog.account("espera", elapsed)
                runlog.event("espera:esgotou", level="WARN" if timeout_seconds > 0 else "INFO", leituras=reads, segundos=round(elapsed, 2),
                             limite_s=timeout_seconds)
                return None
            self.page.wait_for_timeout(_POLL_MS)

    def wait_for(self, check, what: str, *, timeout_seconds: float = 60):
        runlog.event("esperar", o_que=what, limite_s=timeout_seconds)
        result = self.poll(check, timeout_seconds=timeout_seconds)
        if result is None:
            self.save_failure(f"espera-{what}")
            runlog.event("esperar:falhou", level="ERRO", o_que=what, limite_s=timeout_seconds)
            raise ScreenError(f"A tela esperada não apareceu: {what}.")
        return result

    def save_failure(self, label: str) -> None:
        """Save the screen as it is, so a failed wait can be seen afterwards."""
        folder = runlog.folder()
        if folder is None:
            return
        try:
            import cv2

            safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in label)[:60]
            path = folder / f"falha-{time.strftime('%H%M%S')}-{safe}.png"
            cv2.imwrite(str(path), self.capture())
            runlog.event("captura_falha", arquivo=path.name)
        except Exception as exc:  # never hide the real error behind a failed screenshot
            runlog.event("captura_falha:erro", level="WARN", erro=str(exc))

    def wait_stable(self, *, settle_seconds: float = 0.2, timeout_seconds: float = 30) -> np.ndarray:
        """Wait until two consecutive captures are practically identical and return the last."""
        started = time.monotonic()
        deadline = started + timeout_seconds
        runlog.event("estabilizar", acomodar_s=settle_seconds, limite_s=timeout_seconds)
        self.pause(settle_seconds)
        previous = self.capture()
        while time.monotonic() < deadline:
            self.page.wait_for_timeout(_POLL_MS)
            current = self.capture()
            if current.shape == previous.shape:
                changed = np.count_nonzero(np.any(current != previous, axis=2))
                fraction = changed / (current.shape[0] * current.shape[1])
                if fraction < 0.002:
                    runlog.event("estabilizar:ok", segundos=round(time.monotonic() - started, 2),
                                 mudanca=round(float(fraction), 5))
                    return current
            previous = current
        runlog.event("estabilizar:esgotou", level="ERRO", segundos=round(time.monotonic() - started, 2))
        raise ScreenError("A tela remota não parou de mudar dentro do tempo esperado.")

    def focus_mega(self) -> None:
        """Click the empty part of the side bar so the Mega window has focus.

        A window without focus swallows the first click, which only focuses it.
        """
        self._focused = True
        height = self.capture().shape[0]
        self.click(32, int(height * 0.6), target="barra_lateral", source="mapa", expect_change=False)
        self.wait_stable()

    def open_favorites(self, entry, what: str, *, attempts: int = 3, wait_seconds: float = 8):
        """Click the star until the favorites menu shows `entry(image)`; return that match.

        Each attempt looks for the star again (the side bar can shift) and never clicks
        while the menu is already open, which would close it.
        """
        found = self.poll(entry, timeout_seconds=0)
        if found is not None:
            return found
        if not self._focused:  # the side-bar click is only needed once per session
            self.focus_mega()
        last: ScreenError | None = None
        for attempt in range(1, attempts + 1):
            runlog.event("favoritos:tentativa", n=attempt, de=attempts, what=what)
            found = self.poll(entry, timeout_seconds=0)
            if found is not None:
                return found
            try:
                self.go("favoritos", lambda: vision.find_icon(self.capture(), "favoritos"))
            except ScreenError as exc:
                last = exc
                self.focus_mega()
                continue
            found = self.poll(entry, timeout_seconds=wait_seconds)
            if found is not None:
                return found
        detail = f" ({last})" if last else ""
        self.save_failure(f"favoritos-{what}")
        raise ScreenError(
            f"A tela esperada não apareceu: {what}. Cliquei na estrela {attempts} vez(es) "
            f"e o menu não abriu{detail}."
        )

    def wait_for_text(self, label: str, *, timeout_seconds: float = 60) -> vision.Box:
        deadline = time.monotonic() + timeout_seconds
        while True:
            matches = vision.match_text(self.read(), label)
            runlog.event("esperar_texto", rotulo=label, encontrados=len(matches))
            if len(matches) == 1:
                return matches[0]
            if time.monotonic() >= deadline:
                self.save_failure(f"texto-{label}")
                raise ScreenError(
                    f"A tela esperada não apareceu: '{label}' foi encontrado {len(matches)} vez(es)."
                )
            self.page.wait_for_timeout(1_000)
