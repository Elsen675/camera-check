"""Pipeline logic with a scripted fake detector (no model, no camera)."""

import time

import cv2
import numpy as np

from app.capture import MockSource
from app.pipeline import Pipeline, resize_to_width
from tests.conftest import FakeDetector, blank, det

ZONE = {"name": "darvaza", "points": [[0.0, 0.5], [0.5, 0.5], [0.5, 1.0], [0.0, 1.0]], "color": "#ff9800"}


def make_pipeline(cm, storage, detector):
    p = Pipeline(cm, storage, detector_factory=lambda cfg: detector, source_factory=lambda cfg: MockSource(fps=50))
    p.detector = detector  # skip async loading for direct process_frame calls
    return p


def test_resize_to_width():
    assert resize_to_width(blank(1920, 1080), 960).shape == (540, 960, 3)
    assert resize_to_width(blank(640, 480), 960).shape == (480, 640, 3)  # never upscales


def test_new_track_logs_one_event_after_min_frames(make_cm, storage):
    cm = make_cm(event_min_frames=3)
    fd = FakeDetector(lambda i, f: [det("person", (100, 100, 200, 400), track_id=7), det("chair", (0, 0, 50, 50), 9)])
    p = make_pipeline(cm, storage, fd)
    for i in range(2):
        p.process_frame(blank(), 1000 + i)
    assert storage.count_events() == 0
    for i in range(2, 10):
        p.process_frame(blank(), 1000 + i)
    events = storage.list_events()
    assert len(events) == 1  # one event per track, not per frame; chair is not "of interest"
    ev = events[0]
    assert ev["kind"] == "detection" and ev["class_name"] == "person" and ev["label"] == "insan"
    assert ev["track_id"] == 7 and ev["thumbnail"] and (storage.data_dir / ev["thumbnail"]).exists()
    assert p.counts == {"person": 1}
    p.executor.shutdown()


def test_untracked_detections_are_counted_but_not_logged(make_cm, storage):
    cm = make_cm(event_min_frames=1)
    p = make_pipeline(cm, storage, FakeDetector(lambda i, f: [det("car", (0, 0, 100, 100), track_id=None)] * 2))
    p.process_frame(blank(), 1.0)
    assert p.counts == {"car": 2}
    assert storage.count_events() == 0
    p.executor.shutdown()


def test_track_forgotten_then_new_event(make_cm, storage):
    cm = make_cm(event_min_frames=1, track_forget_seconds=2)
    script = {0: [det("dog", (0, 0, 50, 50), 1)], 1: [], 2: [], 3: [det("dog", (0, 0, 50, 50), 1)]}
    p = make_pipeline(cm, storage, FakeDetector(lambda i, f: script.get(i, [])))
    for i, ts in enumerate([0.0, 1.0, 5.0, 6.0]):
        p.process_frame(blank(), ts)
    assert storage.count_events() == 2  # dog left (forgotten) and came back
    p.executor.shutdown()


def test_rule_in_zone_fires_actions(make_cm, storage):
    cm = make_cm(
        event_min_frames=1, zones=[ZONE],
        rules=[{"name": "darvazada insan", "classes": ["person"], "zone": "darvaza", "min_seconds": 1,
                "cooldown": 60, "actions": ["snapshot", "clip"]}],
        clip={"pre_seconds": 1, "post_seconds": 1},
    )
    # frame 640x480: zone = left-bottom quarter. Person A's feet at (150, 400) -> inside; B at (500, 400) -> outside
    fd = FakeDetector(lambda i, f: [det("person", (100, 100, 200, 400), 1), det("person", (450, 100, 550, 400), 2)])
    p = make_pipeline(cm, storage, fd)
    p.clips._run_async = lambda fn: fn()  # write clips synchronously in the test
    matches = []
    t0 = time.time()
    for i in range(30):
        matches += p.process_frame(blank(), t0 + i * 0.1)
    p.executor.shutdown(wait=True)
    assert [(m.rule.name, m.obj.track_id) for m in matches] == [("darvazada insan", 1)]
    rule_events = storage.list_events(kind="rule")
    assert len(rule_events) == 1
    ev = rule_events[0]
    assert ev["zone"] == "darvaza" and ev["rule"] == "darvazada insan"
    assert set(ev["actions"]) == {"snapshot", "clip", "log"}
    assert ev["snapshot"] and (storage.data_dir / ev["snapshot"]).exists()
    assert ev["clip"] and (storage.data_dir / ev["clip"]).stat().st_size > 0
    snap = cv2.imread(str(storage.data_dir / ev["snapshot"]))
    assert snap.shape == (480, 640, 3)
    # the zone was drawn (orange tint inside the zone on a black frame)
    assert snap[450, 50].sum() > 0
    detections = storage.list_events(kind="detection")
    assert {e["track_id"] for e in detections} == {1, 2}
    assert {e["zone"] for e in detections} == {"darvaza", None}


def test_config_change_updates_rules_and_restarts(make_cm, storage):
    cm = make_cm()
    fd = FakeDetector()
    p = make_pipeline(cm, storage, fd)
    cm.update({"rules": [{"name": "x", "actions": ["log"]}], "confidence": 0.7})
    assert [r.name for r in p.rules.rules] == ["x"]
    assert fd.confidence == 0.7
    cm.update({"source": "other.mp4"})
    assert p._restart_capture.is_set()
    cm.update({"model": "yolo11s.pt"})
    assert p._reload_detector.is_set()
    p.executor.shutdown()


def test_threaded_run_with_mock_source(make_cm, storage):
    cm = make_cm(event_min_frames=2, fps_limit=30,
                 rules=[{"name": "hər şey", "cooldown": 0, "actions": ["log"]}])
    fd = FakeDetector(lambda i, f: [det("cat", (10, 10, 100, 100), 3)])
    p = Pipeline(cm, storage, detector_factory=lambda cfg: fd, source_factory=lambda cfg: MockSource(fps=50))
    p.start()
    try:
        assert p.wait_ready(10)
        end = time.time() + 10
        while time.time() < end and (storage.count_events(kind="rule") == 0 or p.get_jpeg()[0] < 5):
            time.sleep(0.05)
        st = p.status()
        assert st["connected"] and st["state"] == "running" and st["source"] == "mock"
        assert st["frames_processed"] >= 5 and st["fps"] > 0
        assert storage.count_events(kind="detection") == 1
        assert storage.count_events(kind="rule") == 1
        seq, jpg = p.get_jpeg()
        assert jpg[:2] == b"\xff\xd8"
        assert p.get_raw_jpeg()[:2] == b"\xff\xd8"
    finally:
        p.stop()
    assert p.state == "stopped"


def test_disconnected_source_shows_placeholder(make_cm, storage):
    class Dead:
        is_live, fps = True, None

        def open(self):
            return False

        def read(self):
            return False, None

        def release(self):
            pass

    cm = make_cm()
    p = Pipeline(cm, storage, detector_factory=lambda cfg: FakeDetector(), source_factory=lambda cfg: Dead())
    p.start()
    try:
        end = time.time() + 5
        while time.time() < end and p.get_jpeg()[1] is None:
            time.sleep(0.05)
        seq, jpg = p.get_jpeg()
        assert jpg is not None
        img = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
        assert img.shape[1] == cm.config.frame_width
        assert p.status()["connected"] is False
    finally:
        p.stop()


def test_detector_load_failure_reported(make_cm, storage):
    def boom(cfg):
        raise RuntimeError("no internet")

    cm = make_cm()
    p = Pipeline(cm, storage, detector_factory=boom, source_factory=lambda cfg: MockSource(fps=50))
    p.start()
    try:
        assert not p.wait_ready(5)
        assert p.status()["state"] == "error" and "no internet" in p.status()["error"]
        # the video keeps flowing without detections
        end = time.time() + 5
        while time.time() < end and p.frames_processed < 3:
            time.sleep(0.05)
        assert p.frames_processed >= 3
    finally:
        p.stop()
