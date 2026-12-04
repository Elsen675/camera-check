"""Video sources (webcam / IP stream / file / mock) and a reconnecting capture thread.

The ``source`` config value decides which one is used:

* ``0``, ``1`` … – local webcam index
* ``rtsp://…`` / ``http(s)://…`` – IP camera stream
* a path to a video file (``.mp4`` …) – played in real time, looped by default
* ``mock`` – generated frames, no camera needed
"""

from __future__ import annotations

import logging
import math
import os
import re
import sys
import threading
import time
from typing import Callable, Protocol

import cv2
import numpy as np

log = logging.getLogger(__name__)

STREAM_PREFIXES = ("rtsp://", "rtsps://", "rtmp://", "http://", "https://", "udp://", "tcp://")


def source_kind(spec: int | str) -> str:
    """Return ``webcam`` | ``stream`` | ``mock`` | ``file``."""
    if isinstance(spec, int):
        return "webcam"
    s = str(spec).strip()
    if s.isdigit():
        return "webcam"
    if s.lower() == "mock":
        return "mock"
    if s.lower().startswith(STREAM_PREFIXES):
        return "stream"
    return "file"


def describe_source(spec: int | str) -> str:
    """Human-readable source string with any password masked."""
    kind = source_kind(spec)
    if kind == "webcam":
        return f"veb-kamera {int(spec)}"
    if kind == "stream":
        return re.sub(r"(://[^:/@]+:)[^@]*@", r"\1***@", str(spec))
    return str(spec)


class FrameSource(Protocol):
    is_live: bool
    fps: float | None

    def open(self) -> bool: ...
    def read(self) -> tuple[bool, np.ndarray | None]: ...
    def release(self) -> None: ...


class OpenCVSource:
    """Webcam, IP stream or video file through ``cv2.VideoCapture``."""

    def __init__(self, spec: int | str, backend: str = "auto"):
        self.spec = int(spec) if source_kind(spec) == "webcam" else str(spec)
        self.kind = source_kind(spec)
        self.backend = backend
        self.is_live = self.kind != "file"
        self.fps: float | None = None
        self._cap: cv2.VideoCapture | None = None

    def _backends(self) -> list[int]:
        names = {
            "dshow": cv2.CAP_DSHOW, "msmf": cv2.CAP_MSMF, "v4l2": cv2.CAP_V4L2,
            "ffmpeg": cv2.CAP_FFMPEG, "any": cv2.CAP_ANY,
        }
        if self.backend != "auto":
            return [names.get(self.backend, cv2.CAP_ANY)]
        if self.kind == "webcam" and sys.platform.startswith("win"):
            # DirectShow opens most USB/built-in webcams fast; Media Foundation as a fallback.
            return [cv2.CAP_DSHOW, cv2.CAP_MSMF, cv2.CAP_ANY]
        if self.kind == "stream":
            return [cv2.CAP_FFMPEG, cv2.CAP_ANY]
        return [cv2.CAP_ANY]

    def open(self) -> bool:
        self.release()
        if self.kind == "stream":
            # TCP is far more reliable than UDP for RTSP over Wi-Fi.
            os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp")
        if self.kind == "file" and not os.path.exists(self.spec):
            log.error("Video file not found: %s", self.spec)
            return False
        for api in self._backends():
            try:
                if self.kind == "stream":
                    params = [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 10000, cv2.CAP_PROP_READ_TIMEOUT_MSEC, 10000]
                    cap = cv2.VideoCapture(self.spec, api, params)
                else:
                    cap = cv2.VideoCapture(self.spec, api)
            except Exception as exc:  # some backends raise instead of failing quietly
                log.debug("backend %s failed: %s", api, exc)
                continue
            if cap is not None and cap.isOpened():
                if self.is_live:
                    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                fps = cap.get(cv2.CAP_PROP_FPS)
                self.fps = fps if fps and 0 < fps < 240 and not math.isnan(fps) else None
                self._cap = cap
                return True
            if cap is not None:
                cap.release()
        return False

    def read(self) -> tuple[bool, np.ndarray | None]:
        if self._cap is None:
            return False, None
        ok, frame = self._cap.read()
        return (ok and frame is not None), frame

    def release(self) -> None:
        if self._cap is not None:
            try:
                self._cap.release()
            finally:
                self._cap = None


class MockSource:
    """Synthetic frames (moving shapes + clock) for running without a camera."""

    is_live = True

    def __init__(self, width: int = 960, height: int = 540, fps: float = 15.0):
        self.width, self.height, self.fps = width, height, fps
        self._t0 = time.monotonic()
        self._last = 0.0
        self._bg = self._make_background()

    def _make_background(self) -> np.ndarray:
        h, w = self.height, self.width
        grad = np.linspace(40, 90, h, dtype=np.uint8)[:, None]
        bg = np.dstack([np.repeat(grad, w, 1)] * 3).copy()
        bg[int(h * 0.65):, :] = (60, 70, 60)  # "ground"
        return bg

    def open(self) -> bool:
        self._t0 = time.monotonic()
        return True

    def read(self) -> tuple[bool, np.ndarray | None]:
        # pace like a real camera
        wait = self._last + 1.0 / self.fps - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        self._last = time.monotonic()
        t = self._last - self._t0
        frame = self._bg.copy()
        h, w = self.height, self.width
        x = int((t * 80) % (w + 200)) - 100
        cv2.rectangle(frame, (x, int(h * 0.45)), (x + 60, int(h * 0.75)), (80, 160, 220), -1)
        cx = int(w / 2 + math.sin(t) * w / 3)
        cv2.circle(frame, (cx, int(h * 0.3)), 30, (200, 120, 60), -1)
        cv2.putText(frame, "MOCK  " + time.strftime("%H:%M:%S"), (20, 40),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.0, (255, 255, 255), 2, cv2.LINE_AA)
        return True, frame

    def release(self) -> None:
        pass


def resolve_file(spec: str) -> str:
    """Relative video paths are tried against the working dir, then the project root."""
    if os.path.isabs(spec) or os.path.exists(spec):
        return spec
    from .config import PROJECT_ROOT

    candidate = PROJECT_ROOT / spec
    return str(candidate) if candidate.exists() else spec


def make_source(spec: int | str, backend: str = "auto") -> FrameSource:
    kind = source_kind(spec)
    if kind == "mock":
        return MockSource()
    if kind == "file":
        spec = resolve_file(str(spec))
    return OpenCVSource(spec, backend=backend)


class CaptureThread(threading.Thread):
    """Reads frames continuously and keeps only the newest one.

    Live sources are drained as fast as they deliver (so there is no lag);
    files are paced to their own FPS. If a source fails to open or stops
    delivering frames it is reopened with exponential backoff.
    """

    MAX_BACKOFF = 30.0
    FAIL_READS_BEFORE_RECONNECT = 5

    def __init__(self, factory: Callable[[], FrameSource], description: str = "", loop_video: bool = True):
        super().__init__(name="capture", daemon=True)
        self._factory = factory
        self.description = description
        self.loop_video = loop_video
        self._stop_evt = threading.Event()
        self._cond = threading.Condition()
        self._frame: np.ndarray | None = None
        self._seq = 0
        self._ts = 0.0
        self.connected = False
        self.ended = False
        self.reconnects = 0
        self.last_error = ""
        self.capture_fps = 0.0

    # -- consumer API ------------------------------------------------------
    def latest(self) -> tuple[np.ndarray | None, int, float]:
        with self._cond:
            return self._frame, self._seq, self._ts

    def wait_new(self, last_seq: int, timeout: float = 1.0) -> tuple[np.ndarray | None, int, float]:
        with self._cond:
            self._cond.wait_for(lambda: self._seq != last_seq or self._stop_evt.is_set(), timeout=timeout)
            return self._frame, self._seq, self._ts

    def stop(self) -> None:
        self._stop_evt.set()
        with self._cond:
            self._cond.notify_all()

    # -- thread ------------------------------------------------------------
    def _publish(self, frame: np.ndarray) -> None:
        with self._cond:
            self._frame = frame
            self._seq += 1
            self._ts = time.time()
            self._cond.notify_all()

    def _sleep(self, seconds: float) -> bool:
        """Interruptible sleep; returns False if stopping."""
        return not self._stop_evt.wait(seconds)

    def run(self) -> None:
        attempt = 0
        while not self._stop_evt.is_set():
            src = self._factory()
            try:
                opened = src.open()
            except Exception as exc:
                opened = False
                self.last_error = str(exc)
            if not opened:
                self.connected = False
                delay = min(self.MAX_BACKOFF, 2.0 ** attempt)
                attempt += 1
                self.last_error = self.last_error or "açıla bilmədi"
                log.warning("Source %s could not be opened, retrying in %.0fs", self.description, delay)
                src.release()
                if not self._sleep(delay):
                    break
                continue
            if attempt or self.reconnects:
                log.info("Source %s connected", self.description)
            attempt = 0
            self.connected = True
            self.last_error = ""
            finished = self._read_loop(src)
            src.release()
            self.connected = False
            if finished:  # video file ended and looping is off
                self.ended = True
                log.info("Video file %s finished", self.description)
                break
            if not self._stop_evt.is_set():
                self.reconnects += 1
                delay = min(self.MAX_BACKOFF, 1.0 * self.reconnects ** 0.5)
                log.warning("Source %s disconnected, reconnecting in %.1fs (#%d)",
                            self.description, delay, self.reconnects)
                if not self._sleep(delay):
                    break
        self.connected = False
        with self._cond:
            self._cond.notify_all()

    def _read_loop(self, src: FrameSource) -> bool:
        """Read until stop/failure. Returns True if a non-looping file ended."""
        fails = 0
        period = (1.0 / src.fps) if (not src.is_live and src.fps) else 0.0
        if not src.is_live and not period:
            period = 1.0 / 25.0
        next_t = time.monotonic()
        frames, t_count = 0, time.monotonic()
        got_any = False
        while not self._stop_evt.is_set():
            ok, frame = src.read()
            if not ok:
                if not src.is_live:
                    if not got_any:
                        self.last_error = "videodan kadr oxuna bilmədi"
                        return False
                    if not self.loop_video:
                        return True
                    # rewind by reopening (works for every container)
                    if not src.open():
                        return False
                    continue
                fails += 1
                if fails >= self.FAIL_READS_BEFORE_RECONNECT:
                    self.last_error = "kadr gəlmir"
                    return False
                if not self._sleep(0.1):
                    return False
                continue
            got_any = True
            fails = 0
            self._publish(frame)
            frames += 1
            now = time.monotonic()
            if now - t_count >= 1.0:
                self.capture_fps = frames / (now - t_count)
                frames, t_count = 0, now
            if period:
                next_t += period
                delay = next_t - time.monotonic()
                if delay > 0:
                    if not self._sleep(delay):
                        return False
                else:
                    next_t = time.monotonic()
        return False
