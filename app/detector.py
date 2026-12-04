"""YOLO detection + ByteTrack tracking (ultralytics)."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Protocol

import numpy as np

log = logging.getLogger(__name__)


@dataclass
class Detection:
    cls_id: int
    cls_name: str
    confidence: float
    box: tuple[float, float, float, float]  # x1, y1, x2, y2 in pixels
    track_id: int | None = None  # None until the tracker confirms the object


class BaseDetector(Protocol):
    model_name: str
    device: str

    def detect(self, frame: np.ndarray) -> list[Detection]: ...
    def reset(self) -> None: ...


def resolve_device(device: str) -> str:
    """``auto`` -> first CUDA GPU if available, otherwise CPU."""
    if device and device != "auto":
        return device
    try:
        import torch

        if torch.cuda.is_available():
            return "cuda:0"
    except Exception:  # pragma: no cover - torch import problems
        pass
    return "cpu"


class YoloDetector:
    def __init__(self, model: str = "yolo11n.pt", confidence: float = 0.5, device: str = "auto",
                 imgsz: int = 640, tracker: str = "bytetrack.yaml"):
        from ultralytics import YOLO  # heavy import, keep lazy

        self.model_name = model
        self.device = resolve_device(device)
        self.confidence = confidence
        self.imgsz = imgsz
        self.tracker = tracker
        log.info("Loading model %s on %s", model, self.device)
        self._model = YOLO(model)
        self.names: dict[int, str] = dict(self._model.names)
        self._persist = False
        # warm-up so the first real frame isn't slow
        self._model.predict(np.zeros((imgsz, imgsz, 3), dtype=np.uint8), device=self.device,
                            imgsz=imgsz, verbose=False)

    def reset(self) -> None:
        """Start fresh track IDs (e.g. after switching source)."""
        self._persist = False

    def detect(self, frame: np.ndarray) -> list[Detection]:
        extra = {"half": True} if self.device.startswith("cuda") else {}
        results = self._model.track(
            frame, persist=self._persist, conf=self.confidence, imgsz=self.imgsz, device=self.device,
            tracker=self.tracker, verbose=False, **extra,
        )
        self._persist = True
        if not results:
            return []
        boxes = results[0].boxes
        if boxes is None or len(boxes) == 0:
            return []
        xyxy = boxes.xyxy.cpu().numpy()
        cls = boxes.cls.cpu().numpy().astype(int)
        conf = boxes.conf.cpu().numpy()
        ids = boxes.id.cpu().numpy().astype(int) if boxes.id is not None else [None] * len(cls)
        out = []
        for b, c, s, i in zip(xyxy, cls, conf, ids):
            out.append(Detection(
                cls_id=int(c), cls_name=self.names.get(int(c), str(c)), confidence=float(s),
                box=(float(b[0]), float(b[1]), float(b[2]), float(b[3])),
                track_id=None if i is None else int(i),
            ))
        return out
