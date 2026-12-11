"""Fast OCR of screenshots with the engine built into Windows, offline.

About twenty times faster than RapidOCR on the machine that runs the robot, but
less careful, so whatever it fails to confirm is read again by `vision`.
"""

from __future__ import annotations

import sys
from functools import lru_cache

import cv2
import numpy as np


LANGUAGE = "pt-BR"
_SCALE = 2  # screen text is about 10 px high, too small for the engine as it is
_BORDER = 24  # thin crops such as one field need room around the text
_PADDING = 3  # same margin as RapidOCR boxes, which field positions are measured from


@lru_cache(maxsize=1)
def _engine():
    """The Windows engine, or None when not on Windows or the packages or the language are missing."""
    if sys.platform != "win32":
        return None
    try:
        from winrt.windows.foundation import collections  # noqa: F401  needed by result.lines
        from winrt.windows.globalization import Language
        from winrt.windows.media.ocr import OcrEngine

        return OcrEngine.try_create_from_language(Language(LANGUAGE))
    except (ImportError, OSError):
        return None


def available() -> bool:
    return _engine() is not None


def _highlighted_areas(image: np.ndarray) -> list[tuple[int, int, int, int]]:
    """Selected rows, menu items and main buttons: white text on blue or navy."""
    blue, green, red = (image[..., index].astype(int) for index in range(3))
    mask = ((red < 60) & (green < 185) & (blue > 110)).astype(np.uint8)
    # Coloured fringes of ordinary text would glue the highlight to its neighbours.
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((9, 15), np.uint8))
    count, _, stats, _ = cv2.connectedComponentsWithStats(mask)
    return [
        (left, top, width, height)
        for left, top, width, height, area in stats[1:count]
        if width >= 30 and height >= 8 and area >= width * height * 0.6
    ]


def prepare(image: np.ndarray) -> np.ndarray:
    """Dark text on white, without the grid lines that are read as "1" or "|"."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    for left, top, width, height in _highlighted_areas(image):
        area = gray[top : top + height, left : left + width]
        background = min(float(np.median(area)), 200.0)
        # Stretch to full contrast: the blue becomes white and the white text black.
        area[:] = np.clip((255.0 - area) * 255.0 / (255.0 - background), 0, 255)
        # Cell borders are shorter here than the general rule below, and read as "1".
        area[:, (area < 200).mean(axis=0) > 0.9] = 255
    ink = (gray < 235).astype(np.uint8)
    for size, thick in (((1, 17), (4, 17)), ((41, 1), (41, 4))):
        # Long and thin only: dark panels must keep their white text.
        long = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones(size[::-1], np.uint8))
        solid = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones(thick[::-1], np.uint8))
        gray[(long == 1) & (solid == 0)] = 255
    return gray


def _recognize(gray: np.ndarray):
    from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap

    height, width = gray.shape
    bitmap = SoftwareBitmap.create_copy_from_buffer(
        np.ascontiguousarray(gray), BitmapPixelFormat.GRAY8, width, height
    )
    return _engine().recognize_async(bitmap).get()


def read(image: np.ndarray) -> list[tuple[str, float, float, float, float]]:
    """Texts as (text, left, top, right, bottom) in the pixels of `image`.

    Words are joined only when close, so neighbouring grid cells stay apart.
    """
    if image.size == 0:
        return []
    gray = cv2.copyMakeBorder(
        prepare(image), _BORDER, _BORDER, _BORDER, _BORDER, cv2.BORDER_CONSTANT, value=255
    )
    gray = cv2.resize(gray, None, fx=_SCALE, fy=_SCALE, interpolation=cv2.INTER_CUBIC)
    found = []
    for line in _recognize(gray).lines:
        group: list = []
        for word in line.words:
            rect = word.bounding_rect
            left, top = rect.x / _SCALE - _BORDER, rect.y / _SCALE - _BORDER
            box = (word.text, left, top, left + rect.width / _SCALE, top + rect.height / _SCALE)
            if group and box[1] - group[-1][3] > max(7.0, 0.9 * (box[4] - box[2])):
                found.append(_join(group))
                group = []
            group.append(box)
        if group:
            found.append(_join(group))
    return found


def _join(words: list) -> tuple[str, float, float, float, float]:
    return (
        " ".join(word[0] for word in words),
        min(word[1] for word in words) - _PADDING,
        min(word[2] for word in words),
        max(word[3] for word in words) + _PADDING,
        max(word[4] for word in words),
    )
