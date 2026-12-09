"""Gate 1: attended, read-only proof that the robot can see and operate Orion.

The probe logs in, records what it sees and then accepts simple commands, so the
operator can check typing, clipboard, downloads and uploads while watching.
Screenshots contain real company data and stay in the Git-ignored data folder.
"""

from __future__ import annotations

import base64
import json
from datetime import datetime
from pathlib import Path

import cv2
from playwright.sync_api import Download, Page

from ..adapters.mega import vision
from ..adapters.mega.login import launch_mega, mega_login, portal_login
from ..adapters.mega.screen import CANVAS, RemoteScreen
from ..browser.downloads import save_download
from ..browser.profile import orion_profile_directory
from ..browser.session import BrowserSession, safe_browser_error_detail
from ..config import AppConfig
from ..credentials import load_credentials


_HELP = """
Comandos (só navegação; não grave nada no Mega):
  ver                 captura a tela e lista os textos lidos
  clicar <texto>      clica no texto (precisa ser único na tela)
  icone favoritos     clica no ícone de favoritos
  digitar <texto>     digita no campo em foco (teste acentos)
  tecla <nome>        ex.: Escape, Enter, Tab, Control+A, Control+C
  area                mostra a área de transferência do navegador
  enviar <arquivo>    arrasta um arquivo local para a área remota (WebFile)
  mapa                lista as coordenadas calibradas para o tamanho atual
  gravar <alvo> x y   calibra um alvo (coordenadas em pixels da área remota)
  ir <alvo>           clica no alvo calibrado, mostrando o trajeto na tela
  esquecer <alvo>     apaga a calibração de um alvo
  sair                encerra
Downloads feitos pelo Mega são salvos automaticamente."""


class _Probe:
    def __init__(self, screen: RemoteScreen, evidence: Path, download_dir: Path) -> None:
        self.screen = screen
        self.evidence = evidence
        self.download_dir = download_dir
        self.step = 0

    def save_download(self, download: Download) -> None:
        print(f"Download salvo em {save_download(download, self.download_dir)}")

    def watch(self, page: Page) -> None:
        page.on("download", self.save_download)

    def look(self, label: str) -> None:
        self.step += 1
        image = self.screen.capture()
        boxes = vision.read_text(image)
        stem = self.evidence / f"{self.step:02d}-{label}"
        cv2.imencode(".png", image)[1].tofile(stem.with_suffix(".png"))
        stem.with_suffix(".json").write_text(
            json.dumps([[box.text, box.x, box.y] for box in boxes], ensure_ascii=False),
            encoding="utf-8",
        )
        print(f"Tela {image.shape[1]}x{image.shape[0]}: " + " | ".join(box.text for box in boxes))

    def upload(self, path: Path) -> None:
        if not path.is_file():
            print("Arquivo não encontrado.")
            return
        self.screen.page.locator(CANVAS).evaluate(
            """(canvas, file) => {
                const bytes = Uint8Array.from(atob(file.data), c => c.charCodeAt(0));
                const transfer = new DataTransfer();
                transfer.items.add(new File([bytes], file.name));
                for (const type of ['dragenter', 'dragover', 'drop']) {
                    canvas.dispatchEvent(new DragEvent(type,
                        {bubbles: true, cancelable: true, dataTransfer: transfer}));
                }
            }""",
            {"name": path.name, "data": base64.b64encode(path.read_bytes()).decode("ascii")},
        )
        print("Arquivo solto na área remota. Confira se ele aparece em \\\\tsclient\\WebFile.")

    def run(self, command: str) -> None:
        name, _, argument = command.partition(" ")
        argument = argument.strip()
        if name == "ver":
            self.look("ver")
        elif name == "clicar" and argument:
            self.screen.click_box(vision.find_text(self.screen.read(), argument))
            self.screen.wait_stable()
            self.look("clicar")
        elif name == "icone" and argument:
            self.screen.click_box(vision.find_icon(self.screen.capture(), argument))
            self.screen.wait_stable()
            self.look("icone")
        elif name == "digitar" and argument:
            self.screen.type_text(argument)
            self.screen.wait_stable()
            self.look("digitar")
        elif name == "tecla" and argument:
            self.screen.press(argument)
            self.screen.wait_stable()
            self.look("tecla")
        elif name == "mapa":
            size = self.screen.size()
            known = self.screen.coords._data.get(self.screen.coords.key(size), {})
            print(f"Área {size[0]}x{size[1]}: " + (", ".join(f"{k}={v}" for k, v in sorted(known.items())) or "vazio"))
        elif name == "gravar" and len(argument.split()) == 3:
            target, x, y = argument.split()
            self.screen.coords.set(self.screen.size(), target, int(x), int(y))
            print(f"{target} gravado em {x},{y}.")
        elif name == "ir" and argument:
            self.screen.go(argument)
            self.screen.wait_stable()
            self.look("ir")
        elif name == "esquecer" and argument:
            self.screen.coords.forget(self.screen.size(), argument)
            print(f"{argument} apagado.")
        elif name == "area":
            print(repr(self.screen.page.evaluate("navigator.clipboard.readText()")))
        elif name == "enviar" and argument:
            self.upload(Path(argument.strip('"')).expanduser())
        else:
            print(_HELP)


def run_probe(config: AppConfig) -> None:
    credentials = load_credentials(config.env_file)
    evidence = config.data_dir / "orion-probe" / f"{datetime.now():%Y%m%d-%H%M%S}"
    evidence.mkdir(parents=True, exist_ok=True)
    with BrowserSession(
        user_data_dir=orion_profile_directory(), maximized=True, timeout_ms=60_000
    ) as session:
        probe = _Probe(None, evidence, config.download_dir)  # type: ignore[arg-type]
        for page in session.pages:
            probe.watch(page)
        session.context.on("page", probe.watch)
        try:
            probe.screen = portal_login(session, config.orion_url, credentials.portal)
            launch_mega(probe.screen)
            mega_login(probe.screen, credentials.app)
            probe.screen.wait_stable()
            probe.look("inicio")
        except Exception as exc:
            print(f"Parei no login: {safe_browser_error_detail(exc)}")
            if probe.screen is None:
                input("Confira a janela do navegador e pressione Enter para fechar. ")
                raise

        print(_HELP)
        while True:
            try:
                command = input("orion> ").strip()
            except (EOFError, KeyboardInterrupt):
                break
            if command == "sair":
                break
            try:
                # Playwright delivers pending download events while it waits.
                probe.screen.page.wait_for_timeout(500)
                if command:
                    probe.run(command)
                    probe.screen.page.wait_for_timeout(1_500)
            except Exception as exc:
                print(f"Não executei: {safe_browser_error_detail(exc)}")
    print(f"Capturas em {evidence}")
