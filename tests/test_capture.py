import time

import numpy as np
import pytest

from app.capture import CaptureThread, MockSource, OpenCVSource, describe_source, make_source, source_kind


@pytest.mark.parametrize("spec,kind", [
    (0, "webcam"), ("1", "webcam"), ("mock", "mock"), ("MOCK", "mock"),
    ("rtsp://admin:pw@192.168.1.64:554/Streaming/Channels/101", "stream"), ("http://cam/video.mjpg", "stream"),
    ("tests/assets/sample.mp4", "file"), (r"C:\videos\a.mp4", "file"),
])
def test_source_kind(spec, kind):
    assert source_kind(spec) == kind


def test_describe_source_masks_password():
    assert describe_source("rtsp://admin:s3cret@10.0.0.2:554/s") == "rtsp://admin:***@10.0.0.2:554/s"
    assert describe_source(0) == "veb-kamera 0"


def test_make_source_types():
    assert isinstance(make_source("mock"), MockSource)
    assert isinstance(make_source(0), OpenCVSource) and make_source(0).is_live
    src = make_source("tests/assets/sample.mp4")
    assert isinstance(src, OpenCVSource) and not src.is_live


def test_mock_source_frames():
    src = MockSource(width=320, height=240, fps=100)
    assert src.open()
    ok, frame = src.read()
    assert ok and frame.shape == (240, 320, 3)


def test_file_source_reads_sample(sample_video):
    src = OpenCVSource(str(sample_video))
    assert src.open() and src.fps == pytest.approx(10, abs=0.5)
    ok, frame = src.read()
    assert ok and frame.shape == (480, 640, 3)
    src.release()


def test_missing_file_fails_to_open(tmp_path):
    assert not OpenCVSource(str(tmp_path / "nope.mp4")).open()


class FlakySource:
    """Fails to open the first ``fail_opens`` times, then delivers ``frames`` frames and 'drops'."""

    is_live = True
    fps = None

    def __init__(self, state):
        self.state = state

    def open(self):
        self.state["opens"] += 1
        return self.state["opens"] > self.state["fail_opens"]

    def read(self):
        if self.state["left"] <= 0:
            return False, None
        self.state["left"] -= 1
        time.sleep(0.005)
        return True, np.zeros((10, 10, 3), np.uint8)

    def release(self):
        pass


def wait_for(cond, timeout=10.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def test_capture_thread_reconnects_with_backoff(monkeypatch):
    monkeypatch.setattr(CaptureThread, "MAX_BACKOFF", 0.05)
    state = {"opens": 0, "fail_opens": 2, "left": 5}
    cap = CaptureThread(lambda: FlakySource(state), "flaky")
    cap.start()
    try:
        assert wait_for(lambda: cap.latest()[1] >= 5)
        # stream "drops" after 5 frames -> thread notices and reconnects
        assert wait_for(lambda: cap.reconnects >= 1 and state["opens"] >= 4)
        state["left"] = 3
        assert wait_for(lambda: cap.latest()[1] >= 8)
    finally:
        cap.stop()
        cap.join(5)
    assert not cap.is_alive()


def test_capture_thread_file_loop_and_end(sample_video):
    cap = CaptureThread(lambda: OpenCVSource(str(sample_video)), "file", loop_video=False)
    cap.start()
    assert wait_for(lambda: cap.latest()[1] > 0)
    frame, seq, _ = cap.wait_new(0, 1.0)
    assert frame is not None and seq > 0
    cap.stop()
    cap.join(5)
    assert not cap.is_alive()


def test_capture_thread_non_looping_file_ends(tmp_path):
    import cv2

    path = tmp_path / "short.mp4"
    vw = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 50, (64, 48))
    for _ in range(5):
        vw.write(np.zeros((48, 64, 3), np.uint8))
    vw.release()
    cap = CaptureThread(lambda: OpenCVSource(str(path)), "short", loop_video=False)
    cap.start()
    assert wait_for(lambda: cap.ended)
    assert cap.latest()[1] == 5
    cap.join(5)
