"""Persistent worker: log in once, then run commands sent by the panel.

The browser and the Mega login stay open between jobs, so a failure, an empty period or
a change of dates never costs another CAPTCHA. The panel talks to it through the control
folder (`comando.json` in, `worker.json` out); only `encerrar` closes the browser.
"""

from __future__ import annotations

import importlib
from datetime import datetime

from ..adapters.mega import follow_up as flow
from ..adapters.mega import forms, invoices, measurements, payment, save_dialog, vision, winocr
from ..adapters.mega import screen as screen_module
from ..adapters.mega.login import launch_mega, mega_login, portal_login
from ..browser.downloads import DownloadCollector
from ..browser.profile import orion_profile_directory
from ..browser.session import BrowserSession, safe_browser_error_detail
from ..config import AppConfig
from ..credentials import load_credentials
from ..errors import ConfigurationError, MegaRpaError
from ..observability import runlog
from . import control

JOBS = ("follow-up", "lancar")


def _reload_modules(screen):
    """Pick up code fixes without touching the browser; returns a screen on the new code."""
    for module in (
        winocr, vision, screen_module, save_dialog, flow, forms, measurements, invoices, payment,
    ):
        importlib.reload(module)
    return screen_module.RemoteScreen(screen.page)


def _parse(args: list[str]):
    """The panel sends the same arguments the CLI takes, so there is one set of rules."""
    from .cli import _parser

    parsed = _parser().parse_args(args)
    if parsed.command not in JOBS:
        raise ConfigurationError("O worker só executa follow-up e lancar.")
    return parsed


def _run_job(config: AppConfig, screen, downloads: DownloadCollector, args: list[str]):
    """One job on the open session. Returns (exit code, screen)."""
    parsed = _parse(args)
    runlog.set_context(etapa=None, medicao=None, contrato=None, tentativa=None)
    if parsed.command == "follow-up":
        from . import follow_up

        first, last = follow_up.begin(config, parsed.inicio, parsed.fim, parsed.limite)
        return follow_up.execute(config, screen, downloads, first, last, parsed.limite, worker=True)
    from . import launch

    limit = None if parsed.todas else parsed.limite
    plan = launch.begin(config, parsed.inicio, parsed.fim, limit, parsed.medicao, parsed.ate)
    return launch.execute(config, screen, downloads, plan, worker=True)


def run_worker(config: AppConfig) -> int:
    credentials = load_credentials(config.env_file)
    login_folder = config.data_dir / "sessao" / f"{datetime.now():%Y%m%d-%H%M%S}"
    runlog.start(login_folder)  # the panel reads the CAPTCHA wait from here
    control.set_worker_state("autenticando", pasta_login=str(login_folder))
    print("Sessão do robô: abrindo o navegador e entrando no Mega (uma vez só).")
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
            control.set_worker_state("falha_login", erro=safe_browser_error_detail(exc))
            control.ask(
                "Confira a janela do navegador e pressione Enter para fechar. ",
                (("", "Fechar"),), alert=True,
            )
            return 2

        while True:
            control.set_worker_state("ocioso")
            print("Sessão pronta: escolha o próximo passo no painel.")
            command = control.wait_command()
            kind = command["tipo"]
            if kind == "encerrar":
                control.set_worker_state("encerrando")
                print("Sessão encerrada pelo painel.")
                return 0
            if kind == "recarregar":
                try:
                    screen = _reload_modules(screen)
                    print("Código recarregado; o login foi mantido.")
                except Exception as exc:
                    print(f"Não consegui recarregar o código: {safe_browser_error_detail(exc)}")
                continue
            if kind != "rodar":
                print(f"Comando desconhecido ignorado: {kind}")
                continue
            args = command.get("args")
            if not isinstance(args, list) or not all(isinstance(item, str) for item in args):
                print("Comando 'rodar' sem argumentos válidos.")
                continue
            control.clear_stop()
            control.set_worker_state("executando", acao=args[0] if args else None, argumentos=args)
            try:
                code, screen = _run_job(config, screen, downloads, args)
            except (ConfigurationError, MegaRpaError, SystemExit) as exc:
                print(f"\aNão iniciei: {exc}")
                runlog.finish()
                code = 2
            except Exception as exc:
                print(f"\aA execução falhou: {safe_browser_error_detail(exc)}")
                runlog.error("worker:falha", exc)
                runlog.finish()
                code = 2
            control.clear_stop()
            control.set_worker_state("ocioso", ultimo_codigo=code)
