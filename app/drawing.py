"""Frame annotation. Text is rendered with a TrueType font through Pillow so that
Azerbaijani letters (ə, ş, ı, ü, ö, ç, ğ) display correctly — OpenCV's built-in
fonts are ASCII only."""

from __future__ import annotations

import logging
import os
from functools import lru_cache
from typing import Iterable

import cv2
import numpy as np

log = logging.getLogger(__name__)

FONT_CANDIDATES = [
    # Windows
    r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\arial.ttf", r"C:\Windows\Fonts\tahoma.ttf",
    # macOS
    "/System/Library/Fonts/Supplemental/Arial.ttf", "/Library/Fonts/Arial.ttf",
    # Linux
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/TTF/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans.ttf",
]

_TRANSLIT = str.maketrans({"ə": "e", "Ə": "E", "ş": "s", "Ş": "S", "ı": "i", "İ": "I", "ü": "u", "Ü": "U",
                           "ö": "o", "Ö": "O", "ç": "c", "Ç": "C", "ğ": "g", "Ğ": "G"})

PALETTE = [
    (56, 56, 255), (151, 157, 255), (31, 112, 255), (29, 178, 255), (49, 210, 207), (10, 249, 72),
    (23, 204, 146), (134, 219, 61), (52, 147, 26), (187, 212, 0), (168, 153, 44), (255, 194, 0),
    (147, 69, 52), (255, 115, 100), (236, 24, 0), (255, 56, 132), (133, 0, 82), (255, 56, 203),
]


def class_color(cls_id: int) -> tuple[int, int, int]:
    return PALETTE[cls_id % len(PALETTE)]


def find_font(preferred: str = "") -> str | None:
    for path in ([preferred] if preferred else []) + FONT_CANDIDATES:
        if path and os.path.isfile(path):
            return path
    return None


class TextRenderer:
    def __init__(self, font_path: str = "", size: int = 16):
        self.size = size
        self._pil_font = None
        try:
            from PIL import ImageFont

            path = find_font(font_path)
            if path:
                self._pil_font = ImageFont.truetype(path, size)
            else:
                self._pil_font = ImageFont.load_default(size=size)
        except Exception as exc:  # Pillow missing or font broken -> OpenCV fallback
            log.warning("No TrueType font available (%s); labels will be transliterated", exc)
        self.render = lru_cache(maxsize=512)(self._render)

    def _render(self, text: str, fg: tuple[int, int, int], bg: tuple[int, int, int]) -> np.ndarray:
        """Return a BGR patch with ``text`` on a filled ``bg`` box."""
        pad = 3
        if self._pil_font is not None:
            from PIL import Image, ImageDraw

            l, t, r, b = self._pil_font.getbbox(text)
            w, h = max(r - l, 1) + 2 * pad, max(b - min(t, 0), self.size) + 2 * pad
            img = Image.new("RGB", (w, h), bg[::-1])
            ImageDraw.Draw(img).text((pad - l, pad), text, font=self._pil_font, fill=fg[::-1])
            return cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2BGR)
        text = text.translate(_TRANSLIT)
        scale = self.size / 30.0
        (w, h), base = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, 1)
        patch = np.full((h + base + 2 * pad, w + 2 * pad, 3), bg, dtype=np.uint8)
        cv2.putText(patch, text, (pad, h + pad), cv2.FONT_HERSHEY_SIMPLEX, scale, fg, 1, cv2.LINE_AA)
        return patch

    def put(self, frame: np.ndarray, text: str, x: int, y_bottom: int,
            bg: tuple[int, int, int], fg: tuple[int, int, int] = (255, 255, 255)) -> None:
        """Paste a label so its bottom-left corner is at (x, y_bottom), clipped to the frame."""
        patch = self.render(text, fg, bg)
        ph, pw = patch.shape[:2]
        fh, fw = frame.shape[:2]
        y0 = y_bottom - ph
        if y0 < 0:
            y0 = min(max(y_bottom, 0), max(fh - ph, 0))
        x0 = min(max(x, 0), max(fw - pw, 0))
        y1, x1 = min(y0 + ph, fh), min(x0 + pw, fw)
        frame[y0:y1, x0:x1] = patch[: y1 - y0, : x1 - x0]


def text_color_for(bg: tuple[int, int, int]) -> tuple[int, int, int]:
    b, g, r = bg
    return (0, 0, 0) if (0.299 * r + 0.587 * g + 0.114 * b) > 150 else (255, 255, 255)


def draw_boxes(frame: np.ndarray, items: Iterable[tuple[tuple[float, float, float, float], str, tuple[int, int, int]]],
               renderer: TextRenderer) -> None:
    for (x1, y1, x2, y2), label, color in items:
        p1, p2 = (int(x1), int(y1)), (int(x2), int(y2))
        cv2.rectangle(frame, p1, p2, color, 2, cv2.LINE_AA)
        renderer.put(frame, label, p1[0], p1[1], bg=color, fg=text_color_for(color))


def status_frame(width: int, height: int, lines: list[str], renderer: TextRenderer) -> np.ndarray:
    """A dark placeholder frame with centred text (shown while disconnected)."""
    frame = np.full((height, width, 3), 24, dtype=np.uint8)
    y = height // 2 - 20 * len(lines) // 2
    for line in lines:
        patch = renderer.render(line, (230, 230, 230), (24, 24, 24))
        x = max((width - patch.shape[1]) // 2, 0)
        renderer.put(frame, line, x, y + patch.shape[0], bg=(24, 24, 24), fg=(230, 230, 230))
        y += patch.shape[0] + 10
    return frame
