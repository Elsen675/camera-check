"""End-to-end: real YOLO model + ByteTrack on the sample video.

Needs the model weights (downloaded automatically by ultralytics on first use,
or already present as ``yolo11n.pt`` in the project folder). Skipped if the
model cannot be loaded (e.g. offline with no cached weights)."""

import time

import pytest

from app.pipeline import Pipeline
from tests.conftest import ROOT


@pytest.fixture(scope="module")
def yolo_available():
    try:
        from app.detector import YoloDetector

        model = ROOT / "yolo11n.pt"
        YoloDetector(str(model) if model.exists() else "yolo11n.pt")
    except Exception as exc:  # pragma: no cover - environment dependent
        pytest.skip(f"YOLO model unavailable: {exc}")


def test_pipeline_on_sample_video(yolo_available, sample_video, make_cm, storage):
    model = ROOT / "yolo11n.pt"
    cm = make_cm(
        source=str(sample_video), model=str(model) if model.exists() else "yolo11n.pt", fps_limit=10,
        rules=[{"name": "insan göründü", "classes": ["person"], "min_seconds": 0.5, "cooldown": 0,
                "actions": ["snapshot", "clip", "telegram"]}],
        clip={"pre_seconds": 1, "post_seconds": 1},
    )
    p = Pipeline(cm, storage, env={})
    p.start()
    try:
        assert p.wait_ready(120), p.status()
        end = time.time() + 40
        while time.time() < end:
            if storage.count_events(kind="detection") >= 1 and storage.count_events(kind="rule") >= 1:
                break
            time.sleep(0.2)
        status = p.status()
        assert status["connected"] and status["frames_processed"] > 0, status
        detections = storage.list_events(kind="detection")
        assert len(detections) >= 1, status
        classes = {e["class_name"] for e in detections}
        assert "person" in classes
        assert all(e["track_id"] is not None for e in detections)
        # tracking: far fewer events than processed frames
        assert len(detections) < status["frames_processed"]
        rule_events = storage.list_events(kind="rule")
        assert rule_events and rule_events[0]["rule"] == "insan göründü"
        end = time.time() + 15
        while time.time() < end and not storage.list_media("clips"):
            time.sleep(0.2)
    finally:
        p.stop()
    ev = storage.get_event(rule_events[-1]["id"])
    assert ev["snapshot"] and (storage.data_dir / ev["snapshot"]).exists()
    assert storage.list_media("clips"), "clip was not written"
