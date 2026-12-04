"""The processing pipeline: capture -> detect/track -> zones -> events/rules ->
actions, plus the annotated JPEG used by the live MJPEG stream.

Runs in its own background thread, separate from the web server."""

from __future__ import annotations

import datetime as dt
import logging
import threading
import time
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any, Callable

import cv2
import numpy as np

from .actions import ActionContext, ActionEvent, ActionRunner
from .capture import CaptureThread, FrameSource, describe_source, make_source
from .clips import ClipManager
from .config import AppConfig, ConfigManager, split_action_spec
from .detector import BaseDetector, Detection
from .drawing import TextRenderer, class_color, draw_boxes, status_frame
from .rules import RuleEngine, RuleMatch, TrackedObject
from .storage import Storage
from .zones import draw_zones, zones_for_box

log = logging.getLogger(__name__)

DetectorFactory = Callable[[AppConfig], BaseDetector]
SourceFactory = Callable[[AppConfig], FrameSource]


def default_detector_factory(cfg: AppConfig) -> BaseDetector:
    from .detector import YoloDetector

    return YoloDetector(cfg.model, confidence=cfg.confidence, device=cfg.device, imgsz=cfg.imgsz)


def default_source_factory(cfg: AppConfig) -> FrameSource:
    return make_source(cfg.source, cfg.webcam_backend)


def resize_to_width(frame: np.ndarray, width: int) -> np.ndarray:
    """Downscale (never upscale) to ``width`` keeping the aspect ratio."""
    h, w = frame.shape[:2]
    if w <= width:
        return frame
    return cv2.resize(frame, (width, max(1, round(h * width / w))), interpolation=cv2.INTER_AREA)


@dataclass
class _Track:
    cls_name: str
    first_ts: float
    last_ts: float
    frames: int = 0
    logged: bool = False
    thumbnail: str | None = None
    best_conf: float = 0.0


class Pipeline:
    PLACEHOLDER_INTERVAL = 1.0
    CLEANUP_INTERVAL = 6 * 3600

    def __init__(self, config_manager: ConfigManager, storage: Storage,
                 detector_factory: DetectorFactory | None = None,
                 source_factory: SourceFactory | None = None,
                 env: dict[str, str] | None = None, action_workers: int = 4):
        self.cm = config_manager
        self.storage = storage
        self._detector_factory = detector_factory or default_detector_factory
        self._source_factory = source_factory or default_source_factory
        cfg = self.cm.config

        self.executor = ThreadPoolExecutor(max_workers=action_workers, thread_name_prefix="action")
        self.clips = ClipManager(cfg.clip.pre_seconds, cfg.clip.post_seconds,
                                 run_async=lambda fn: self.executor.submit(fn))
        self.actions = ActionRunner(ActionContext(storage, lambda: self.cm.config, self.clips, env), self.executor)
        self.rules = RuleEngine(cfg.rules)
        self.renderer = TextRenderer(cfg.font_path, size=16)

        self.detector: BaseDetector | None = None
        self.capture: CaptureThread | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._restart_capture = threading.Event()
        self._reload_detector = threading.Event()
        self._detector_loading = False

        self._frame_lock = threading.Lock()
        self._jpeg: bytes | None = None
        self._jpeg_seq = 0
        self._raw: np.ndarray | None = None

        self._tracks: dict[int, _Track] = {}
        self.counts: dict[str, int] = {}
        self.fps = 0.0
        self.frames_processed = 0
        self.events_logged = 0
        self.rules_fired = 0
        self.state = "stopped"
        self.error = ""
        self.started_at = time.time()
        self._last_placeholder = 0.0
        self._last_cleanup = 0.0
        self.cm.subscribe(self._on_config_change)

    # ------------------------------------------------------------------ lifecycle
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self.started_at = time.time()
        self.state = "starting"
        self._start_detector_load()
        self._start_capture()
        self._thread = threading.Thread(target=self._loop, name="pipeline", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        if self.capture:
            self.capture.stop()
        if self._thread:
            self._thread.join(timeout)
        if self.capture:
            self.capture.join(timeout)
        self.clips.flush()
        self.executor.shutdown(wait=True, cancel_futures=False)
        self.state = "stopped"

    def _start_capture(self) -> None:
        if self.capture:
            self.capture.stop()
            self.capture.join(5)
        cfg = self.cm.config
        self.capture = CaptureThread(lambda: self._source_factory(self.cm.config),
                                     description=describe_source(cfg.source), loop_video=cfg.loop_video)
        self.capture.start()

    def _start_detector_load(self) -> None:
        """Load the model in the background so video shows up immediately."""
        if self._detector_loading:
            return
        self._detector_loading = True

        def load() -> None:
            try:
                self.state = "loading_model"
                self.detector = self._detector_factory(self.cm.config)
                self.error = ""
                self.state = "running"
                log.info("Detector ready: %s on %s", self.detector.model_name, self.detector.device)
            except Exception as exc:
                log.exception("Loading the detection model failed")
                self.detector = None
                self.state = "error"
                self.error = f"Model yüklənmədi: {exc}"
            finally:
                self._detector_loading = False

        threading.Thread(target=load, name="model-loader", daemon=True).start()

    def wait_ready(self, timeout: float = 120.0) -> bool:
        end = time.time() + timeout
        while time.time() < end:
            if self.detector is not None and not self._detector_loading:
                return True
            if self.state == "error":
                return False
            time.sleep(0.05)
        return False

    # ------------------------------------------------------------------ config
    def _on_config_change(self, old: AppConfig, new: AppConfig) -> None:
        if (old.source, old.webcam_backend, old.loop_video) != (new.source, new.webcam_backend, new.loop_video):
            self._restart_capture.set()
        if (old.model, old.device, old.imgsz) != (new.model, new.device, new.imgsz):
            self._reload_detector.set()
        elif old.confidence != new.confidence and self.detector is not None and hasattr(self.detector, "confidence"):
            self.detector.confidence = new.confidence
        if old.rules != new.rules:
            self.rules.set_rules(new.rules)
        if old.clip != new.clip:
            self.clips.configure(new.clip.pre_seconds, new.clip.post_seconds)
        if old.font_path != new.font_path:
            self.renderer = TextRenderer(new.font_path, size=16)

    # ------------------------------------------------------------------ outputs
    def get_jpeg(self) -> tuple[int, bytes | None]:
        with self._frame_lock:
            return self._jpeg_seq, self._jpeg

    def get_raw_jpeg(self) -> bytes | None:
        with self._frame_lock:
            raw = self._raw
        if raw is None:
            return None
        ok, buf = cv2.imencode(".jpg", raw, [cv2.IMWRITE_JPEG_QUALITY, 90])
        return buf.tobytes() if ok else None

    def status(self) -> dict[str, Any]:
        cfg = self.cm.config
        cap = self.capture
        det = self.detector
        return {
            "state": self.state,
            "error": self.error or (cap.last_error if cap and not cap.connected else ""),
            "connected": bool(cap and cap.connected),
            "source": describe_source(cfg.source),
            "video_ended": bool(cap and cap.ended),
            "reconnects": cap.reconnects if cap else 0,
            "model": cfg.model,
            "device": det.device if det else "",
            "fps": round(self.fps, 1),
            "capture_fps": round(cap.capture_fps, 1) if cap else 0.0,
            "counts": dict(self.counts),
            "counts_labels": {k: cfg.display_name(k) for k in self.counts},
            "frames_processed": self.frames_processed,
            "events_logged": self.events_logged,
            "rules_fired": self.rules_fired,
            "active_clips": self.clips.active,
            "uptime": round(time.time() - self.started_at),
        }

    # ------------------------------------------------------------------ loop
    def _loop(self) -> None:
        last_seq = 0
        next_t = 0.0
        while not self._stop.is_set():
            try:
                if self._restart_capture.is_set():
                    self._restart_capture.clear()
                    self._reset_tracking()
                    self._start_capture()
                    last_seq = 0
                if self._reload_detector.is_set() and not self._detector_loading:
                    self._reload_detector.clear()
                    self._reset_tracking()
                    self._start_detector_load()
                if time.time() - self._last_cleanup > self.CLEANUP_INTERVAL:
                    self._last_cleanup = time.time()
                    self.storage.cleanup(self.cm.config.storage.retention_days)

                cap = self.capture
                assert cap is not None
                frame, seq, ts = cap.wait_new(last_seq, timeout=0.5)
                if frame is None or seq == last_seq:
                    if not cap.connected:
                        self._publish_placeholder()
                    continue
                period = 1.0 / self.cm.config.fps_limit
                now = time.monotonic()
                if now < next_t:
                    if self._stop.wait(next_t - now):
                        break
                    frame, seq, ts = cap.latest()  # newest frame after waiting (frame skipping)
                next_t = max(next_t + period, time.monotonic())
                last_seq = seq
                self.process_frame(frame, time.time())
            except Exception:
                log.exception("Pipeline iteration failed")
                self._stop.wait(0.5)

    def _reset_tracking(self) -> None:
        for tid in list(self._tracks):
            self.rules.forget_track(tid)
        self._tracks.clear()
        self.counts = {}
        if self.detector is not None:
            self.detector.reset()

    def _publish_placeholder(self) -> None:
        if time.monotonic() - self._last_placeholder < self.PLACEHOLDER_INTERVAL:
            return
        self._last_placeholder = time.monotonic()
        cfg = self.cm.config
        cap = self.capture
        lines = ["Kamera bağlantısı yoxdur", describe_source(cfg.source)]
        if cap and cap.ended:
            lines = ["Video bitdi", describe_source(cfg.source)]
        elif cap and cap.last_error:
            lines.append(f"({cap.last_error}) — yenidən qoşulur…")
        else:
            lines.append("Qoşulur…")
        w = cfg.frame_width
        img = status_frame(w, w * 9 // 16, lines, self.renderer)
        self.counts = {}
        self._set_jpeg(img, None)

    def _set_jpeg(self, annotated: np.ndarray, raw: np.ndarray | None) -> bytes | None:
        ok, buf = cv2.imencode(".jpg", annotated, [cv2.IMWRITE_JPEG_QUALITY, 80])
        if not ok:
            return None
        data = buf.tobytes()
        with self._frame_lock:
            self._jpeg = data
            self._jpeg_seq += 1
            if raw is not None:
                self._raw = raw
        return data

    # ------------------------------------------------------------------ per frame
    def process_frame(self, frame: np.ndarray, ts: float | None = None) -> list[RuleMatch]:
        """Process one frame. Public so tests can drive the pipeline deterministically."""
        ts = time.time() if ts is None else ts
        cfg = self.cm.config
        raw = resize_to_width(frame, cfg.frame_width)
        h, w = raw.shape[:2]
        detector = self.detector
        dets: list[Detection] = detector.detect(raw) if detector is not None else []

        interest = set(cfg.classes_of_interest)
        objects: list[TrackedObject] = []
        draw_items = []
        counts: Counter[str] = Counter()
        for d in dets:
            interesting = d.cls_name in interest
            if not interesting and not cfg.show_other_classes:
                continue
            label = cfg.display_name(d.cls_name)
            text = f"{label} {d.confidence:.0%}" + (f" #{d.track_id}" if d.track_id is not None else "")
            draw_items.append((d.box, text, class_color(d.cls_id) if interesting else (140, 140, 140)))
            if not interesting:
                continue
            counts[d.cls_name] += 1
            if d.track_id is not None:
                objects.append(TrackedObject(
                    track_id=d.track_id, cls_name=d.cls_name, label=label, confidence=d.confidence,
                    box=d.box, zones=zones_for_box(d.box, w, h, cfg.zones),
                ))
        self.counts = dict(counts)

        annotated = raw.copy()
        for name, (zx, zy), color in draw_zones(annotated, cfg.zones):
            self.renderer.put(annotated, name, zx, zy, bg=color)
        draw_boxes(annotated, draw_items, self.renderer)
        stamp = dt.datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")
        self.renderer.put(annotated, stamp, 6, h - 6, bg=(0, 0, 0))

        self._update_tracks(objects, raw, ts, cfg)
        matches = self.rules.evaluate(objects, ts)
        for m in matches:
            self._fire(m, raw, annotated, ts, cfg)

        jpeg = self._set_jpeg(annotated, raw)
        if jpeg is not None:
            self.clips.push(jpeg, ts)
        self.frames_processed += 1
        self._tick_fps()
        return matches

    def _tick_fps(self) -> None:
        now = time.monotonic()
        last = getattr(self, "_last_tick", None)
        self._last_tick = now
        if last is not None and now > last:
            inst = 1.0 / (now - last)
            self.fps = inst if self.fps == 0 else 0.85 * self.fps + 0.15 * inst

    def _save_thumbnail(self, raw: np.ndarray, obj: TrackedObject, ts: float) -> str | None:
        h, w = raw.shape[:2]
        x1, y1, x2, y2 = obj.box
        pad_x, pad_y = (x2 - x1) * 0.15, (y2 - y1) * 0.15
        xa, ya = int(max(0, x1 - pad_x)), int(max(0, y1 - pad_y))
        xb, yb = int(min(w, x2 + pad_x)), int(min(h, y2 + pad_y))
        if xb - xa < 2 or yb - ya < 2:
            return None
        crop = raw[ya:yb, xa:xb]
        scale = 160.0 / max(crop.shape[:2])
        if scale < 1:
            crop = cv2.resize(crop, (max(1, int(crop.shape[1] * scale)), max(1, int(crop.shape[0] * scale))),
                              interpolation=cv2.INTER_AREA)
        ok, buf = cv2.imencode(".jpg", crop, [cv2.IMWRITE_JPEG_QUALITY, 80])
        if not ok:
            return None
        name = f"{dt.datetime.fromtimestamp(ts):%Y%m%d_%H%M%S}_{obj.cls_name.replace(' ', '-')}_{obj.track_id}_{uuid.uuid4().hex[:6]}.jpg"
        (self.storage.media_dir("thumbs") / name).write_bytes(buf.tobytes())
        return f"thumbs/{name}"

    def _update_tracks(self, objects: list[TrackedObject], raw: np.ndarray, ts: float, cfg: AppConfig) -> None:
        source = describe_source(cfg.source)
        for obj in objects:
            tr = self._tracks.get(obj.track_id)
            if tr is None:
                tr = _Track(cls_name=obj.cls_name, first_ts=ts, last_ts=ts)
                self._tracks[obj.track_id] = tr
            tr.frames += 1
            tr.last_ts = ts
            tr.best_conf = max(tr.best_conf, obj.confidence)
            if not tr.logged and tr.frames >= cfg.event_min_frames:
                tr.logged = True
                tr.thumbnail = self._save_thumbnail(raw, obj, ts)
                self.storage.add_event(
                    kind="detection", ts=ts, track_id=obj.track_id, class_name=obj.cls_name, label=obj.label,
                    confidence=obj.confidence, zone=", ".join(obj.zones) or None, thumbnail=tr.thumbnail,
                    actions=["log"], source=source,
                )
                self.events_logged += 1
        for tid, tr in list(self._tracks.items()):
            if ts - tr.last_ts > cfg.track_forget_seconds:
                del self._tracks[tid]
                self.rules.forget_track(tid)

    def _fire(self, match: RuleMatch, raw: np.ndarray, annotated: np.ndarray, ts: float, cfg: AppConfig) -> None:
        obj, rule = match.obj, match.rule
        specs = list(rule.actions)
        names = [split_action_spec(s)[0] for s in specs]
        if "log" not in names:  # log is always on
            specs.append("log")
            names.append("log")
        tr = self._tracks.get(obj.track_id)
        thumb = tr.thumbnail if tr and tr.thumbnail else self._save_thumbnail(raw, obj, ts)
        zone = match.zone or (", ".join(obj.zones) or None)
        event_id = self.storage.add_event(
            kind="rule", ts=ts, track_id=obj.track_id, class_name=obj.cls_name, label=obj.label,
            confidence=obj.confidence, zone=zone, rule=rule.name, actions=names, thumbnail=thumb,
            source=describe_source(cfg.source),
        )
        self.rules_fired += 1
        event = ActionEvent(event_id=event_id, ts=ts, rule=rule.name, cls_name=obj.cls_name, label=obj.label,
                            confidence=obj.confidence, track_id=obj.track_id, zone=zone, frame=annotated.copy())
        self.actions.dispatch(event, specs)
