from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import ConfigManager  # noqa: E402
from app.detector import Detection  # noqa: E402
from app.storage import Storage  # noqa: E402

COCO_ID = {"person": 0, "bicycle": 1, "car": 2, "motorcycle": 3, "bus": 5, "truck": 7, "bird": 14, "cat": 15,
           "dog": 16, "chair": 56}


def det(cls: str, box, track_id: int | None = 1, conf: float = 0.9) -> Detection:
    return Detection(cls_id=COCO_ID.get(cls, 0), cls_name=cls, confidence=conf, box=tuple(map(float, box)),
                     track_id=track_id)


class FakeDetector:
    """Returns scripted detections: ``script(call_index, frame) -> list[Detection]``."""

    model_name = "fake.pt"
    device = "cpu"

    def __init__(self, script: Callable[[int, np.ndarray], list[Detection]] | list[list[Detection]] | None = None):
        self.script = script or (lambda i, f: [])
        self.calls = 0
        self.resets = 0
        self.confidence = 0.5

    def detect(self, frame):
        i = self.calls
        self.calls += 1
        if callable(self.script):
            return self.script(i, frame)
        return self.script[i] if i < len(self.script) else []

    def reset(self):
        self.resets += 1


@pytest.fixture
def make_cm(tmp_path) -> Callable[..., ConfigManager]:
    def factory(**overrides: Any) -> ConfigManager:
        data: dict[str, Any] = {"source": "mock", "storage": {"data_dir": str(tmp_path / "data")},
                                "server": {"open_browser": False}, "rules": []}
        data.update(overrides)
        path = tmp_path / "config.yaml"
        path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
        return ConfigManager(path)

    return factory


@pytest.fixture
def storage(tmp_path) -> Storage:
    s = Storage(tmp_path / "data")
    yield s
    s.close()


@pytest.fixture(scope="session")
def sample_video() -> Path:
    from tests.assets.make_sample import DEFAULT_OUT, make_sample

    if not DEFAULT_OUT.exists():
        make_sample(DEFAULT_OUT)
    return DEFAULT_OUT


def blank(w: int = 640, h: int = 480) -> np.ndarray:
    return np.zeros((h, w, 3), np.uint8)
