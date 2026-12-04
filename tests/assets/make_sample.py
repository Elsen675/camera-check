"""Create ``tests/assets/sample.mp4`` — a short test clip with people and a bus.

No camera (and often no internet) is available where the tests run, so the clip
is synthesized from the two sample photos that ship inside the ``ultralytics``
package (``bus.jpg``, ``zidane.jpg``): a slow pan/zoom over each photo, so the
tracker sees the same objects move across consecutive frames. If those images
are missing, purely synthetic frames are produced instead (no real objects).

Usage:  python tests/assets/make_sample.py [output.mp4]
"""

from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
DEFAULT_OUT = HERE / "sample.mp4"
W, H, FPS = 640, 480, 10


def _asset(name: str) -> np.ndarray | None:
    try:
        from ultralytics.utils import ASSETS
    except Exception:
        return None
    path = Path(ASSETS) / name
    return cv2.imread(str(path)) if path.exists() else None


def _pan(img: np.ndarray, n: int, zoom_from: float, zoom_to: float, y_from: float, y_to: float) -> list[np.ndarray]:
    frames = []
    ih, iw = img.shape[:2]
    for i in range(n):
        t = i / max(n - 1, 1)
        zoom = zoom_from + (zoom_to - zoom_from) * t
        cw, ch = min(iw, int(iw / zoom)), min(ih, int(iw / zoom * H / W))
        cx = (iw - cw) // 2
        cy = int((ih - ch) * (y_from + (y_to - y_from) * t))
        crop = img[cy:cy + ch, cx:cx + cw]
        frames.append(cv2.resize(crop, (W, H), interpolation=cv2.INTER_AREA))
    return frames


def synthetic_frames(n: int = 60) -> list[np.ndarray]:
    frames = []
    for i in range(n):
        f = np.full((H, W, 3), 50, np.uint8)
        x = 40 + i * 8
        cv2.rectangle(f, (x, 200), (x + 60, 380), (60, 140, 220), -1)
        frames.append(f)
    return frames


def make_sample(out: Path = DEFAULT_OUT) -> Path:
    bus, zidane = _asset("bus.jpg"), _asset("zidane.jpg")
    frames: list[np.ndarray] = []
    if bus is not None:
        frames += _pan(bus, 50, 1.0, 1.15, 0.55, 0.75)
    if zidane is not None:
        frames += _pan(zidane, 40, 1.0, 1.2, 0.3, 0.5)
    if not frames:
        frames = synthetic_frames()
    out.parent.mkdir(parents=True, exist_ok=True)
    vw = cv2.VideoWriter(str(out), cv2.VideoWriter_fourcc(*"mp4v"), FPS, (W, H))
    for f in frames:
        vw.write(f)
    vw.release()
    return out


if __name__ == "__main__":
    path = make_sample(Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_OUT)
    print(f"written {path}")
