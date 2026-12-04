"""Clip recording: a rolling pre-buffer of JPEG frames plus post-event capture,
written to H.264 MP4 (browser/phone playable) via the ffmpeg binary bundled in
``imageio-ffmpeg``; falls back to OpenCV's ``mp4v`` if that is unavailable."""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import cv2
import numpy as np

log = logging.getLogger(__name__)


def write_video(path: str | Path, frames: list[np.ndarray], fps: float) -> bool:
    """Write BGR frames to an MP4 file. Returns True on success."""
    if not frames:
        return False
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    h, w = frames[0].shape[:2]
    w2, h2 = w - w % 2, h - h % 2  # yuv420p needs even dimensions
    frames = [f if f.shape[:2] == (h2, w2) else cv2.resize(f, (w2, h2)) for f in frames]
    fps = float(min(max(fps, 1.0), 30.0))
    tmp = path.with_name(path.stem + ".part" + path.suffix)
    try:
        import imageio_ffmpeg

        writer = imageio_ffmpeg.write_frames(
            str(tmp), (w2, h2), fps=fps, codec="libx264", pix_fmt_in="bgr24", pix_fmt_out="yuv420p",
            quality=None, bitrate=None, macro_block_size=2, ffmpeg_log_level="error",
            output_params=["-crf", "26", "-preset", "veryfast", "-movflags", "+faststart"],
        )
        writer.send(None)
        for f in frames:
            writer.send(np.ascontiguousarray(f).tobytes())
        writer.close()
        tmp.replace(path)
        return True
    except Exception as exc:
        log.warning("H.264 writer unavailable (%s), falling back to OpenCV mp4v", exc)
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
    vw = cv2.VideoWriter(str(tmp), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w2, h2))
    if not vw.isOpened():
        log.error("Could not open video writer for %s", path)
        return False
    for f in frames:
        vw.write(f)
    vw.release()
    tmp.replace(path)
    return True


@dataclass
class _Recording:
    path: Path
    end_ts: float
    frames: list[tuple[float, bytes]] = field(default_factory=list)
    callbacks: list[Callable[[bool], None]] = field(default_factory=list)


class ClipManager:
    """Feed it every processed (annotated) frame with :meth:`push`; call
    :meth:`request` when a clip is wanted. Frames are kept JPEG-encoded to keep
    the pre-buffer small (~5 MB instead of ~80 MB for 5 s at 960 px)."""

    def __init__(self, pre_seconds: float = 5.0, post_seconds: float = 5.0,
                 run_async: Callable[[Callable[[], None]], None] | None = None):
        self.pre_seconds = pre_seconds
        self.post_seconds = post_seconds
        self._buffer: deque[tuple[float, bytes]] = deque()
        self._active: list[_Recording] = []
        self._lock = threading.Lock()
        self._run_async = run_async or (lambda fn: threading.Thread(target=fn, daemon=True).start())

    def configure(self, pre_seconds: float, post_seconds: float) -> None:
        with self._lock:
            self.pre_seconds, self.post_seconds = pre_seconds, post_seconds

    @property
    def active(self) -> int:
        with self._lock:
            return len(self._active)

    def push(self, jpeg: bytes, ts: float | None = None) -> None:
        ts = time.time() if ts is None else ts
        done: list[_Recording] = []
        with self._lock:
            self._buffer.append((ts, jpeg))
            while self._buffer and ts - self._buffer[0][0] > self.pre_seconds:
                self._buffer.popleft()
            for rec in self._active:
                rec.frames.append((ts, jpeg))
                if ts >= rec.end_ts:
                    done.append(rec)
            self._active = [r for r in self._active if r not in done]
        for rec in done:
            self._run_async(lambda rec=rec: self._finish(rec))

    def request(self, path: str | Path, callback: Callable[[bool], None] | None = None,
                now: float | None = None) -> None:
        now = time.time() if now is None else now
        path = Path(path)
        with self._lock:
            # if a clip with the same target is already recording, just extend it
            for rec in self._active:
                if rec.path == path:
                    rec.end_ts = max(rec.end_ts, now + self.post_seconds)
                    if callback:
                        rec.callbacks.append(callback)
                    return
            rec = _Recording(path=path, end_ts=now + self.post_seconds, frames=list(self._buffer))
            if callback:
                rec.callbacks.append(callback)
            self._active.append(rec)

    def flush(self) -> None:
        """Write out all unfinished clips now (used on shutdown)."""
        with self._lock:
            pending, self._active = self._active, []
        for rec in pending:
            self._finish(rec)

    def _finish(self, rec: _Recording) -> None:
        ok = False
        try:
            frames = []
            for _, jpg in rec.frames:
                img = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
                if img is not None:
                    frames.append(img)
            if len(rec.frames) >= 2:
                span = rec.frames[-1][0] - rec.frames[0][0]
                fps = (len(rec.frames) - 1) / span if span > 0 else 10.0
            else:
                fps = 10.0
            ok = write_video(rec.path, frames, fps)
            if ok:
                log.info("Clip saved: %s (%d frames, %.1f fps)", rec.path.name, len(frames), fps)
        except Exception:
            log.exception("Writing clip %s failed", rec.path)
        for cb in rec.callbacks:
            try:
                cb(ok)
            except Exception:
                log.exception("clip callback failed")
