"""Record every operator-visible action: where the mouse went, how far, how long."""

from __future__ import annotations

import json
import math
from collections import Counter
from pathlib import Path


class ActionLog:
    """Keeps actions in memory and appends them to a JSONL file when one is set.

    Typed text is never stored, only its length.
    """

    def __init__(self, path: Path | None = None) -> None:
        self.path = path
        self.items: list[dict] = []
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)

    def add(self, *, kind: str, target: str, source: str, ms: int, start=None, end=None, **extra) -> None:
        item: dict = {"n": len(self.items) + 1, "tipo": kind, "alvo": target, "fonte": source, "ms": ms}
        if start is not None and end is not None:
            item["de"] = list(start)
            item["para"] = list(end)
            item["dist_px"] = round(math.dist(start, end))
        item.update(extra)
        self.items.append(item)
        if self.path is not None:
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(item, ensure_ascii=False) + "\n")

    def summary(self) -> str:
        if not self.items:
            return "Nenhuma ação registrada."
        sources = Counter(item["fonte"] for item in self.items)
        total_ms = sum(item["ms"] for item in self.items)
        by_source = ", ".join(f"{name}: {count}" for name, count in sorted(sources.items()))
        vision = sorted({item["alvo"] for item in self.items if item["fonte"] == "visao"})
        text = f"{len(self.items)} ações em {total_ms / 1000:.1f}s ({by_source})."
        if vision:
            text += " Aprendidos por visão: " + ", ".join(vision) + "."
        return text
