"""Locate text and icons in screenshots of the remote desktop, entirely offline."""

from __future__ import annotations

import hashlib
import time
import unicodedata
from collections.abc import Callable, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from ...errors import ScreenError
from ...observability import runlog
from . import winocr


TEMPLATE_DIR = Path(__file__).with_name("templates")


@dataclass(frozen=True, slots=True)
class Box:
    """A match in image pixels; x and y are the center."""

    text: str
    x: int
    y: int
    width: int
    height: int


def normalize(text: str) -> str:
    """Compare without accents, case or spacing, which the OCR does not keep reliably."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(char for char in decomposed.casefold() if char.isalnum())


def decode_png(data: bytes) -> np.ndarray:
    image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ScreenError("A captura da tela remota não pôde ser lida.")
    return image


_REMEMBERED_TEXTS = 8000


class _RememberingRecognizer:
    """Recognise each distinct piece of text once.

    Recognition is nearly all of the OCR time (a full grid takes about 20 s) and
    most of the screen does not change between two looks at it.
    """

    def __init__(self, recognize) -> None:
        self._recognize = recognize
        self._seen: dict = {}

    def __call__(self, images, return_word_box: bool = False):
        if isinstance(images, np.ndarray):
            images = [images]
        keys = [
            (image.shape, return_word_box, hashlib.blake2b(image.tobytes(), digest_size=16).digest())
            for image in images
        ]
        if len(self._seen) > _REMEMBERED_TEXTS:
            self._seen.clear()
        new = {key: image for key, image in zip(keys, images) if key not in self._seen}
        elapsed = 0.0
        if new:
            results, elapsed = self._recognize(list(new.values()), return_word_box)
            self._seen.update(zip(new, results))
        return [self._seen[key] for key in keys], elapsed


@lru_cache(maxsize=2)
def _ocr_engine(upscale: bool = True):
    from rapidocr_onnxruntime import RapidOCR

    # One line per batch is about twice as fast on this kind of CPU. Without the
    # upscaling, detection is faster but joins neighbouring cells of thin strips.
    options = {} if upscale else {"det_limit_type": "max", "det_limit_side_len": 1600}
    engine = RapidOCR(rec_batch_num=1, **options)
    engine.text_rec = _RememberingRecognizer(engine.text_rec)
    return engine


# --- which engine reads the screen ------------------------------------------

_careful = 0
_spent = {"rápidas": [0, 0.0], "precisas": [0, 0.0]}


@contextmanager
def accurate():
    """Read the screen with RapidOCR inside this block: slower and more careful.

    Use it to extract unknown content, where nothing can confirm what was read.
    """
    global _careful
    _careful += 1
    try:
        yield
    finally:
        _careful -= 1


def _fast() -> bool:
    return not _careful and winocr.available()


def confirm(check: Callable[[], object]):
    """Run `check` with the fast reading; when it confirms nothing, once more carefully.

    `check` reads the screen and returns something true only for what it expected.
    So a wrong value is never accepted, and absence needs both engines to agree.
    """
    result = check()
    if result or not _fast():
        runlog.event("confirmar", resultado=bool(result), releitura=False)
        return result
    runlog.event("confirmar:releitura_precisa", motivo="leitura rápida não confirmou")
    with accurate():
        second = check()
    runlog.event("confirmar", resultado=bool(second), releitura=True)
    return second


@contextmanager
def _timed(kind: str):
    started = time.perf_counter()
    try:
        yield
    finally:
        _spent[kind][0] += 1
        elapsed = time.perf_counter() - started
        _spent[kind][1] += elapsed
        runlog.account("ocr " + kind, elapsed)


def take_timings() -> str:
    """Screen readings since the last call, for the run log."""
    parts = []
    for kind, spent in _spent.items():
        if spent[0]:
            parts.append(f"{spent[0]} {kind} {spent[1]:.1f}s")
        spent[0], spent[1] = 0, 0.0
    return ", ".join(parts)


def read_screen(image: np.ndarray) -> list[Box]:
    """Texts of a screenshot, or of a part of it, in the pixels of `image`."""
    if not _fast():
        return read_text(image, upscale=False)
    started = time.perf_counter()
    with _timed("rápidas"):
        boxes = [
            Box(text, int((left + right) / 2), int((top + bottom) / 2), int(right - left), int(bottom - top))
            for text, left, top, right, bottom in winocr.read(image)
        ]
    runlog.event("ocr", motor="winocr", imagem=f"{image.shape[1]}x{image.shape[0]}",
                 ms=round((time.perf_counter() - started) * 1000), n=len(boxes),
                 textos=[box.text for box in boxes][:60])
    return boxes


def read_text(image: np.ndarray, *, upscale: bool = True) -> list[Box]:
    """RapidOCR, for documents and for the careful second reading."""
    started = time.perf_counter()
    with _timed("precisas"):
        result, _ = _ocr_engine(upscale)(image, use_cls=False)
    boxes = []
    for points, text, _score in result or []:
        xs = [point[0] for point in points]
        ys = [point[1] for point in points]
        boxes.append(
            Box(
                text,
                int((min(xs) + max(xs)) / 2),
                int((min(ys) + max(ys)) / 2),
                int(max(xs) - min(xs)),
                int(max(ys) - min(ys)),
            )
        )
    runlog.event("ocr", motor="rapidocr", imagem=f"{image.shape[1]}x{image.shape[0]}", upscale=upscale,
                 ms=round((time.perf_counter() - started) * 1000), n=len(boxes),
                 textos=[box.text for box in boxes][:60])
    return boxes


def match_text(boxes: Sequence[Box], label: str, *, min_ratio: float = 0.85) -> list[Box]:
    """Return the best matches for a label; exact matches win over approximate ones."""
    wanted = normalize(label)
    if not wanted:
        raise ValueError("O texto procurado não pode ser vazio.")
    scored = [(SequenceMatcher(None, wanted, normalize(box.text)).ratio(), box) for box in boxes]
    best = max((ratio for ratio, _ in scored), default=0.0)
    if best < min_ratio:
        return []
    return [box for ratio, box in scored if ratio == best]


def find_text(boxes: Sequence[Box], label: str) -> Box:
    matches = match_text(boxes, label)
    if len(matches) != 1:
        raise ScreenError(f"Esperava um único texto '{label}' na tela; encontrei {len(matches)}.")
    return matches[0]


def find_icon(image: np.ndarray, name: str, *, threshold: float = 0.8) -> Box:
    template = cv2.imread(str(TEMPLATE_DIR / f"{name}.png"), cv2.IMREAD_COLOR)
    if template is None:
        raise ScreenError(f"Recorte de referência ausente: {name}.")
    height, width = template.shape[:2]
    # The star lives in the side bar; searching only there avoids look-alikes in modules.
    scores = cv2.matchTemplate(image[:, :90], template, cv2.TM_CCOEFF_NORMED) if (
        name == "favoritos" and image.shape[1] > 90
    ) else cv2.matchTemplate(image, template, cv2.TM_CCOEFF_NORMED)
    _, best, _, (left, top) = cv2.minMaxLoc(scores)
    runlog.event("icone", nome=name, semelhanca=round(float(best), 3), limite=threshold, x=left, y=top)
    if best < threshold:
        raise ScreenError(f"Ícone '{name}' não encontrado (semelhança {best:.2f}).")
    # Blank the neighbourhood of the best hit; a second hit means the icon is ambiguous.
    scores[max(0, top - height) : top + height, max(0, left - width) : left + width] = -1
    if cv2.minMaxLoc(scores)[1] >= threshold:
        raise ScreenError(f"Há mais de um ícone '{name}' na tela.")
    return Box(name, left + width // 2, top + height // 2, width, height)


def selected_row_y(image: np.ndarray, left: int, right: int, top: int, bottom: int) -> int | None:
    """Center of the highlighted grid row (blue when focused, navy otherwise)."""
    region = image[top:bottom, left:right].astype(int)
    blue, green, red = region[..., 0], region[..., 1], region[..., 2]
    highlighted = ((red < 40) & (green < 140) & (blue > 110)).mean(axis=1) > 0.5
    rows = np.flatnonzero(highlighted)
    if rows.size == 0:
        return None
    first = np.split(rows, np.flatnonzero(np.diff(rows) > 3) + 1)[0]
    return top + int((first[0] + first[-1]) / 2)


def has_pending_approval_rows(image: np.ndarray, left: int, right: int, top: int, bottom: int) -> bool:
    """Whether any grid row has the "Em Aprovação" blue, meaning the filter did not apply."""
    region = image[top:bottom, left:right].astype(int)
    blue, green, red = region[..., 0], region[..., 1], region[..., 2]
    matching = (abs(red - 114) < 20) & (abs(green - 185) < 20) & (abs(blue - 214) < 20)
    return bool((matching.mean(axis=1) > 0.5).sum() >= 8)


# --- fast lookups: template matching and OCR of small regions only ----------

Region = tuple[int, int, int, int]  # left, top, right, bottom


@lru_cache(maxsize=64)
def _gray_template(name: str) -> np.ndarray:
    template = cv2.imread(str(TEMPLATE_DIR / f"{name}.png"), cv2.IMREAD_GRAYSCALE)
    if template is None:
        raise ScreenError(f"Recorte de referência ausente: {name}.")
    return template


def match_template(image: np.ndarray, name: str, *, threshold: float = 0.8) -> Box | None:
    """Locate a fixed button or label in milliseconds; None when absent or ambiguous."""
    template = _gray_template(name)
    height, width = template.shape
    if image.shape[0] < height or image.shape[1] < width:
        return None
    scores = cv2.matchTemplate(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), template, cv2.TM_CCOEFF_NORMED)
    _, best, _, (left, top) = cv2.minMaxLoc(scores)
    if best < threshold:
        runlog.event("template", nome=name, achou=False, semelhanca=round(float(best), 3), limite=threshold)
        return None
    scores[max(0, top - height) : top + height, max(0, left - width) : left + width] = -1
    second = float(cv2.minMaxLoc(scores)[1])
    if second >= max(threshold, best - 0.03):
        runlog.event("template", nome=name, achou=False, motivo="ambíguo", semelhanca=round(float(best), 3),
                     segunda=round(second, 3))
        return None
    runlog.event("template", nome=name, achou=True, semelhanca=round(float(best), 3),
                 x=left + width // 2, y=top + height // 2)
    return Box(name, left + width // 2, top + height // 2, width, height)


def read_region(image: np.ndarray, region: Region) -> list[Box]:
    """OCR one part of the screen, returning full-screen coordinates."""
    left, top = max(0, region[0]), max(0, region[1])
    right, bottom = min(image.shape[1], region[2]), min(image.shape[0], region[3])
    return [
        Box(box.text, box.x + left, box.y + top, box.width, box.height)
        for box in read_screen(image[top:bottom, left:right])
    ]


def read_strip(image: np.ndarray, y: int, *, half_height: int = 9) -> list[Box]:
    """OCR a single grid row. Padding helps the text detector on very thin images."""
    top = max(0, y - half_height)
    if _fast():
        return [Box(box.text, box.x, y, box.width, box.height) for box in read_screen(image[top : y + half_height + 1])]
    padded = cv2.copyMakeBorder(
        image[top : y + half_height + 1], 24, 24, 0, 0, cv2.BORDER_CONSTANT, value=(255, 255, 255)
    )
    return [Box(box.text, box.x, y, box.width, box.height) for box in read_text(padded)]


def read_line(image: np.ndarray, region: Region) -> str:
    """Recognise one line of text, such as a form field, without text detection."""
    left, top, right, bottom = region
    crop = image[max(0, top) : bottom, max(0, left) : right]
    if _fast():
        return " ".join(box.text for box in sorted(read_screen(crop), key=lambda box: box.x))
    started = time.perf_counter()
    with _timed("precisas"):
        result, _ = _ocr_engine()(crop, use_det=False, use_cls=False)
    text = " ".join(item[0] for item in result or [])
    runlog.event("ocr", motor="rapidocr-linha", regiao=list(region),
                 ms=round((time.perf_counter() - started) * 1000), texto=text)
    return text


def has_dark_content(image: np.ndarray, region: Region, *, fraction: float = 0.03) -> bool:
    """Whether a region that is blank when empty has text or a highlighted row."""
    left, top, right, bottom = region
    gray = cv2.cvtColor(image[max(0, top) : bottom, max(0, left) : right], cv2.COLOR_BGR2GRAY)
    return bool((gray < 150).mean() > fraction)
