"""Polygon zones in normalized (0–1) coordinates."""

from __future__ import annotations

from typing import Iterable, Sequence

import cv2
import numpy as np

from .config import ZoneConfig

Point = tuple[float, float]


def point_in_polygon(pt: Point, polygon: Sequence[Point]) -> bool:
    """Ray-casting point-in-polygon test. Points on an edge count as inside."""
    x, y = pt
    n = len(polygon)
    if n < 3:
        return False
    inside = False
    for i in range(n):
        x1, y1 = polygon[i]
        x2, y2 = polygon[(i + 1) % n]
        # on-edge check (collinear and within the segment bounds)
        cross = (x - x1) * (y2 - y1) - (y - y1) * (x2 - x1)
        if abs(cross) < 1e-12 and min(x1, x2) - 1e-12 <= x <= max(x1, x2) + 1e-12 \
                and min(y1, y2) - 1e-12 <= y <= max(y1, y2) + 1e-12:
            return True
        if (y1 > y) != (y2 > y):
            x_int = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
            if x < x_int:
                inside = not inside
    return inside


def bottom_center(box: Sequence[float]) -> Point:
    """Bottom-centre of an ``(x1, y1, x2, y2)`` box — roughly where an object touches the ground."""
    x1, _y1, x2, y2 = box
    return ((x1 + x2) / 2.0, y2)


def normalized_anchor(box: Sequence[float], width: int, height: int) -> Point:
    bx, by = bottom_center(box)
    return (bx / float(width), by / float(height))


def zones_for_box(box: Sequence[float], width: int, height: int, zones: Iterable[ZoneConfig]) -> list[str]:
    """Names of all zones that contain the box's bottom-centre point."""
    anchor = normalized_anchor(box, width, height)
    return [z.name for z in zones if point_in_polygon(anchor, z.points)]


def hex_to_bgr(color: str) -> tuple[int, int, int]:
    c = color.lstrip("#")
    r, g, b = int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
    return (b, g, r)


def to_pixels(points: Sequence[Point], width: int, height: int) -> np.ndarray:
    return np.array([[round(x * width), round(y * height)] for x, y in points], dtype=np.int32)


def draw_zones(frame: np.ndarray, zones: Iterable[ZoneConfig], alpha: float = 0.25) -> list[tuple[str, tuple[int, int], tuple[int, int, int]]]:
    """Fill zones semi-transparently and outline them, in place.

    Returns ``(name, label_position, colour)`` so the caller can render
    the (possibly non-ASCII) names with a proper font.
    """
    zones = list(zones)
    if not zones:
        return []
    h, w = frame.shape[:2]
    overlay = frame.copy()
    labels = []
    for z in zones:
        pts = to_pixels(z.points, w, h)
        color = hex_to_bgr(z.color)
        cv2.fillPoly(overlay, [pts], color)
        top = pts[np.argmin(pts[:, 1])]
        labels.append((z.name, (int(top[0]), max(int(top[1]) - 4, 0)), color))
    cv2.addWeighted(overlay, alpha, frame, 1 - alpha, 0, dst=frame)
    for z in zones:
        cv2.polylines(frame, [to_pixels(z.points, w, h)], True, hex_to_bgr(z.color), 2, cv2.LINE_AA)
    return labels
