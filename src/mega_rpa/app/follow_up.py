"""Command: log in, run the Follow-Up export and record every step.

When it stops, the browser stays open: "r" reloads the screen code and tries again
in the same session, so a fix does not require another login and CAPTCHA.
"""

from __future__ import annotations

import importlib
import time
from datetime import date, datetime
from pathlib import Path

import cv2

from ..adapters.mega.actionlog import ActionLog
from ..adapters.mega import follow_up as flow
from ..adapters.mega import save_dialog
from ..adapters.mega import screen as screen_module
from ..adapters.mega import vision, winocr
from ..adapters.mega.follow_up import next_week
from ..adapters.mega.login import launch_mega, mega_login, portal_login
from ..browser.downloads import DownloadCollector
from ..observability import runlog
from ..browser.profile import orion_profile_directory
from ..browser.session import BrowserSession, safe_browser_error_detail
from ..config import AppConfig
from ..credentials import load_credentials
from ..documents.review import review_period
from ..errors import ConfigurationError
from . import control


def _period(start: str | None, end: str | None) -> tuple[date, date]:
    if start is None and end is None:
        return next_week(date.today())
    if start is None or end is None:
        raise ConfigurationError("Informe --inicio e --fim juntos.")
    try:
        first, last = (datetime.strptime(value, "%d/%m/%Y").date() for value in (start, end))
    except ValueError as exc:
        raise ConfigurationError("Use datas no formato DD/MM/AAAA.") from exc
    if first > last:
        raise ConfigurationError("--inicio não pode ser depois de --fim.")
    return first, last


class _Recorder:
    """Save a capture and the elapsed time of each step (real data; kept in .local)."""

    def __init__(self, folder: Path, screen: screen_module.RemoteScreen) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        self.folder = folder
        self.screen = screen
        self.count = 0
        self.last = time.monotonic()

    def __call__(self, name: str) -> None:
        if name != "erro":
            control.raise_if_stopped()
        self.count += 1
        elapsed, self.last = time.monotonic() - self.last, time.monotonic()
        readings = vision.take_timings()
        print(f"  [{name}] {elapsed:.1f}s" + (f" (leituras: {readings})" if readings else ""))
        runlog.event("passo", nome=name, segundos=round(elapsed, 2), leituras=readings, captura=f"{self.count:03d}-{name}.png")
        try:
            image = self.screen.capture()
            cv2.imencode(".png", image)[1].tofile(self.folder / f"{self.count:03d}-{name}.png")
        except Exception:
            print("  (não consegui capturar a tela)")


def run_command(config: AppConfig, start: str | None, end: str | None, limit: int | None) -> int:
    first, last = _period(start, end)
    session_folder = config.data_dir / "follow-up" / f"{datetime.now():%Y%m%d-%H%M%S}"
    runlog.start(session_folder)
    runlog.event("execucao:inicio", comando="follow-up", inicio=str(first), fim=str(last), limite=limit)
    if limit is not None and limit < 1:
        raise ConfigurationError("--limite precisa ser positivo.")
    credentials = load_credentials(config.env_file)
    print(f"Follow-Up de Medições: pagamento de {first:%d/%m/%Y} a {last:%d/%m/%Y}.")
    with BrowserSession(
        user_data_dir=orion_profile_directory(), maximized=True, timeout_ms=60_000
    ) as session:
        downloads = DownloadCollector(session)
        try:
            screen = portal_login(session, config.orion_url, credentials.portal)
            launch_mega(screen)
            mega_login(screen, credentials.app)
            screen.wait_stable()
        except Exception as exc:
            print(f"\aParei no login: {safe_browser_error_detail(exc)}")
            control.ask(
                "Confira a janela do navegador e pressione Enter para fechar. ",
                (("", "Fechar"),), alert=True,
            )
            return 2

        while True:
            run_folder = config.data_dir / "follow-up" / f"{datetime.now():%Y%m%d-%H%M%S}"
            record = _Recorder(run_folder, screen)
            screen.actions = ActionLog(run_folder / "acoes.jsonl")
            code = 0
            try:
                flow.run_follow_up(
                    screen, downloads, first, last, config.download_dir, limit=limit, step=record
                )
                print("Conferindo os anexos baixados (boleto, nota e valores)...")
                review_period(
                    config.download_dir / f"{first:%Y-%m-%d}_a_{last:%Y-%m-%d}", config.extra_holidays
                )
            except Exception as exc:
                code = 2
                print(f"\aParei: {safe_browser_error_detail(exc)}")
                record("erro")
            print(f"Capturas em {run_folder}")
            print(screen.actions.summary())
            answer = control.ask(
                "[r] tentar de novo sem novo login, [Enter] fechar: ",
                (("r", "Tentar de novo sem novo login"), ("", "Fechar")), alert=True,
            ).strip().lower()
            if answer != "r":
                return code
            try:
                for module in (winocr, vision, screen_module, save_dialog, flow):
                    importlib.reload(module)
                screen = screen_module.RemoteScreen(screen.page)
            except Exception as exc:
                print(f"Não consegui recarregar o código: {safe_browser_error_detail(exc)}")
