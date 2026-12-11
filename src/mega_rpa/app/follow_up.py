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
    first, last = begin(config, start, end, limit)
    credentials = load_credentials(config.env_file)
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

        code, _ = execute(config, screen, downloads, first, last, limit)
        return code


def _recover(where: str, reason: str, options: tuple[tuple[str, str], ...]) -> str:
    """A step failed in a persistent session: show it in the panel and let the operator choose."""
    print(f"\aFalhou em «{where}»: {reason}")
    return control.ask(f"Falhou em «{where}»: {reason}", options, alert=True)


def _gate(where: str) -> str:
    """Between measurements: if the panel asked for a pause, wait here for the operator."""
    if not control.pause_requested():
        return ""
    control.clear_pause()
    runlog.event("pausa:inicio", onde=where)
    answer = control.ask(
        "Pausado pelo painel. O que fazer agora?",
        (
            ("", "Continuar"),
            ("pular", "Pular esta medição"),
            ("voltar", "Voltar e filtrar de novo"),
            ("periodo", "Mudar o período e filtrar de novo"),
            ("parar", "Parar a execução"),
        ),
    )
    if answer == "parar":
        raise control.StopRequested("Parada pedida na pausa.")
    return answer


def ask_period(current: tuple[date, date]) -> tuple[date, date] | None:
    """Wait for the panel to send the new dates (or cancel). Each period is its own batch."""
    control.set_worker_state(
        "aguardando_periodo", acao="follow-up", inicio=f"{current[0]:%d/%m/%Y}", fim=f"{current[1]:%d/%m/%Y}"
    )
    print("Escolha o novo período no painel.")
    try:
        while True:
            command = control.wait_command(interruptible=True)
            if command["tipo"] == "cancelar_periodo":
                return None
            if command["tipo"] != "mudar_periodo":
                print(f"Comando ignorado enquanto espero o período: {command['tipo']}")
                continue
            try:
                return _period(command.get("inicio"), command.get("fim"))
            except ConfigurationError as exc:
                print(f"\aPeríodo recusado: {exc}")
    finally:
        control.set_worker_state("executando", acao="follow-up")


def begin(config: AppConfig, start: str | None, end: str | None, limit: int | None) -> tuple[date, date]:
    """Validate the period and open the log folder of one run; returns the period."""
    first, last = _period(start, end)
    if limit is not None and limit < 1:
        raise ConfigurationError("--limite precisa ser positivo.")
    session_folder = config.data_dir / "follow-up" / f"{datetime.now():%Y%m%d-%H%M%S}"
    runlog.start(session_folder)
    runlog.event("execucao:inicio", comando="follow-up", inicio=str(first), fim=str(last), limite=limit)
    print(f"Follow-Up de Medições: pagamento de {first:%d/%m/%Y} a {last:%d/%m/%Y}.")
    return first, last


def execute(
    config: AppConfig, screen: screen_module.RemoteScreen, downloads: DownloadCollector,
    first: date, last: date, limit: int | None, *, worker: bool = False,
) -> tuple[int, screen_module.RemoteScreen]:
    """Run the export on an already logged-in screen, offering a retry in the same session.

    In `worker` mode a clean run returns at once and the question only appears when
    something went wrong or the period had nothing; leaving keeps the browser logged in.
    Returns the exit code and the screen (reloaded when the code was).
    """
    period = (first, last)

    def new_period():
        nonlocal period
        picked = ask_period(period)
        if picked is not None:
            period = picked
        return picked

    again = "Tentar de novo sem novo login"
    leave = "Voltar ao painel (mantém o login)" if worker else "Fechar"
    while True:
        first, last = period
        run_folder = config.data_dir / "follow-up" / f"{datetime.now():%Y%m%d-%H%M%S}"
        record = _Recorder(run_folder, screen)
        screen.actions = ActionLog(run_folder / "acoes.jsonl")
        code = 0
        empty = False
        try:
            report = flow.run_follow_up(
                screen, downloads, first, last, config.download_dir, limit=limit, step=record,
                recover=_recover if worker else None, gate=_gate if worker else None,
                new_period=new_period if worker else None,
            )
            first, last = period  # the walk may have moved to another batch
            empty = not report
            if not empty:
                print("Conferindo os anexos baixados (boleto, nota e valores)...")
                review_period(
                    config.download_dir / f"{first:%Y-%m-%d}_a_{last:%Y-%m-%d}", config.extra_holidays
                )
        except control.StopRequested:
            print("Parada pedida; a sessão continua aberta." if worker else "Parada pedida.")
            return (1 if worker else 2), screen
        except Exception as exc:
            code = 2
            print(f"\aParei: {safe_browser_error_detail(exc)}")
            runlog.error("parou", exc)
            record("erro")
        print(f"Capturas em {run_folder}")
        print(screen.actions.summary())
        if worker and code == 0 and not empty:
            return 0, screen
        if worker:
            if empty:
                prompt = f"Nenhuma medição liberada de {first:%d/%m/%Y} a {last:%d/%m/%Y}."
                options = (("r", "Filtrar de novo"), ("periodo", "Mudar o período"), ("", leave))
            else:
                prompt = f"A execução parou. Período: {first:%d/%m/%Y} a {last:%d/%m/%Y}."
                options = (("r", again), ("periodo", "Mudar o período"), ("", leave))
        else:
            prompt = f"[r] tentar de novo sem novo login, [Enter] {leave.lower()}: "
            options = (("r", again), ("", leave))
        answer = control.ask(prompt, options, alert=True).strip().lower()
        if answer == "periodo":
            try:
                if new_period() is None:
                    continue  # cancelled: ask again about the same period
            except control.StopRequested:
                return 1, screen
            answer = "r"
        if answer != "r":
            return code, screen
        try:
            for module in (winocr, vision, screen_module, save_dialog, flow):
                importlib.reload(module)
            screen = screen_module.RemoteScreen(screen.page)
        except Exception as exc:
            print(f"Não consegui recarregar o código: {safe_browser_error_detail(exc)}")
