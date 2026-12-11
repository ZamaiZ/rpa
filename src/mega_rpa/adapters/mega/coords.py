"""Calibrated click targets for the fixed Mega screens, keyed by canvas size.

The Mega layout never changes, so once a target was measured it is clicked
directly. The file is local to each machine (`coords.local.json`, gitignored)
because the maximised canvas size depends on the monitor and browser chrome.
"""

from __future__ import annotations

import json
from pathlib import Path

from ...errors import ScreenError
from ...observability import runlog
from .layout import SEED


DEFAULT_FILE = Path(".local") / "coords.local.json"


class CoordMap:
    def __init__(self, path: Path = DEFAULT_FILE) -> None:
        self.path = path
        self._data: dict[str, dict[str, list[int]]] = {}
        if path.is_file():
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise ScreenError(f"Não foi possível ler {path}: {exc.__class__.__name__}.") from exc
            if isinstance(raw, dict):
                self._data = raw

    @staticmethod
    def key(size: tuple[int, int]) -> str:
        return f"{size[0]}x{size[1]}"

    def known_sizes(self) -> list[str]:
        return sorted(self._data)

    def require_size(self, size: tuple[int, int]) -> None:
        """A size never seen before is simply learned: targets are saved under that size."""
        if self.key(size) not in SEED and self.key(size) not in self._data:
            # Some clicks in invoices/payment/login use fixed offsets measured at 1360x768.
            runlog.event("mapa:tamanho_fora_do_padrao", tela=self.key(size), padrao=sorted(SEED))
            print(f"Aviso: tela {self.key(size)} difere do padrão {', '.join(sorted(SEED))}; "
                  "alguns cliques usam posições fixas. No Docker use MEGA_RPA_VIEWPORT=1360x768.")
        if self._data and self.key(size) not in self._data:
            runlog.event("mapa:tamanho_novo", tela=self.key(size), conhecidos=self.known_sizes())
            print(f"Tamanho {self.key(size)} ainda não calibrado (já há {', '.join(self.known_sizes())}); aprendendo.")

    def get(self, size: tuple[int, int], target: str) -> tuple[int, int] | None:
        point = self._data.get(self.key(size), {}).get(target) or SEED.get(self.key(size), {}).get(target)
        runlog.event("mapa:consulta", alvo=target, tela=self.key(size), achou=bool(point),
                     ponto=list(point) if point else None)
        return (int(point[0]), int(point[1])) if point else None

    def set(self, size: tuple[int, int], target: str, x: int, y: int) -> None:
        old = self._data.get(self.key(size), {}).get(target)
        self._data.setdefault(self.key(size), {})[target] = [int(x), int(y)]
        runlog.event("mapa:gravar", alvo=target, tela=self.key(size), novo=[int(x), int(y)], anterior=old)
        self.save()

    def forget(self, size: tuple[int, int], target: str) -> None:
        if self._data.get(self.key(size), {}).pop(target, None) is not None:
            runlog.event("mapa:esquecer", alvo=target, tela=self.key(size))
            self.save()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self._data, indent=2, sort_keys=True), encoding="utf-8")
