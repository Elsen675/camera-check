import time
from unittest import mock

import cv2
import numpy as np
import requests

from app.actions import REGISTRY, ActionContext, ActionEvent, ActionRunner
from app.actions import sound as sound_mod
from app.actions.base import slugify
from app.clips import ClipManager, write_video
from app.config import AppConfig, KNOWN_ACTIONS, validate_config


def make_event(storage, rule="gecə insan", **kw):
    eid = storage.add_event(kind="rule", rule=rule, class_name="person", label="insan")
    frame = np.full((120, 160, 3), 128, np.uint8)
    return ActionEvent(event_id=eid, ts=time.time(), rule=rule, cls_name="person", label="insan",
                       confidence=0.87, track_id=5, zone="darvaza", frame=frame, **kw)


def make_ctx(storage, cfg: AppConfig | None = None, env=None, clips=None):
    cfg = cfg or AppConfig()
    return ActionContext(storage=storage, get_config=lambda: cfg, clip_manager=clips, env=env or {})


def test_registry_matches_known_actions():
    assert set(REGISTRY) == KNOWN_ACTIONS


def test_slugify():
    assert slugify("gecə insan darvazada") == "gece-insan-darvazada"
    assert slugify("Şüşə/../ğ") == "suse-g"
    assert slugify("***") == "event"


def test_snapshot_writes_jpeg_and_updates_event(storage):
    runner = ActionRunner(make_ctx(storage))
    ev = make_event(storage)
    result = runner.dispatch(ev, ["snapshot"])[0]
    path = storage.data_dir / result["snapshot"]
    assert path.exists() and cv2.imread(str(path)).shape == (120, 160, 3)
    assert storage.get_event(ev.event_id)["snapshot"] == result["snapshot"]
    assert "gece-insan" in path.name


def test_telegram_skips_without_token(storage, caplog):
    runner = ActionRunner(make_ctx(storage, env={}))
    with mock.patch("requests.post") as post:
        r = runner.dispatch(make_event(storage), ["telegram"])[0]
        runner.dispatch(make_event(storage), ["telegram"])
    post.assert_not_called()
    assert r == {"skipped": True}
    assert sum("TELEGRAM_BOT_TOKEN" in m for m in caplog.messages) == 1  # warned once


def test_telegram_sends_photo(storage):
    env = {"TELEGRAM_BOT_TOKEN": "123:ABC", "TELEGRAM_CHAT_ID": "42"}
    runner = ActionRunner(make_ctx(storage, env=env))
    with mock.patch("requests.post") as post:
        post.return_value.ok = True
        r = runner.dispatch(make_event(storage), ["telegram"])[0]
    assert r == {"sent": True}
    url = post.call_args.args[0]
    kwargs = post.call_args.kwargs
    assert url == "https://api.telegram.org/bot123:ABC/sendPhoto"
    assert kwargs["data"]["chat_id"] == "42"
    assert "gecə insan" in kwargs["data"]["caption"] and "insan (87%)" in kwargs["data"]["caption"]
    name, data, mime = kwargs["files"]["photo"]
    assert mime == "image/jpeg" and data[:2] == b"\xff\xd8"


def test_telegram_errors_do_not_raise_or_leak_token(storage, caplog):
    env = {"TELEGRAM_BOT_TOKEN": "SECRET-TOKEN", "TELEGRAM_CHAT_ID": "42"}
    runner = ActionRunner(make_ctx(storage, env=env))
    with mock.patch("requests.post", side_effect=requests.ConnectionError("https://api.telegram.org/botSECRET-TOKEN")):
        assert runner.dispatch(make_event(storage), ["telegram"])[0] == {"sent": False}
    with mock.patch("requests.post") as post:
        post.return_value.ok = False
        post.return_value.status_code = 401
        post.return_value.json.return_value = {"description": "Unauthorized"}
        assert runner.dispatch(make_event(storage), ["telegram"])[0] == {"sent": False}
    assert not any("SECRET-TOKEN" in m for m in caplog.messages)


def test_webhook_posts_json(storage):
    cfg = validate_config({"webhook": {"url": "http://relay.local/on"}})
    runner = ActionRunner(make_ctx(storage, cfg))
    with mock.patch("requests.post") as post:
        post.return_value.status_code = 200
        assert runner.dispatch(make_event(storage), ["webhook"])[0] == {"sent": True}
        runner.dispatch(make_event(storage), [{"webhook": {"url": "http://other/x"}}])
    first, second = post.call_args_list
    assert first.args[0] == "http://relay.local/on"
    body = first.kwargs["json"]
    assert body["rule"] == "gecə insan" and body["class"] == "person" and body["zone"] == "darvaza"
    assert second.args[0] == "http://other/x"


def test_webhook_without_url_is_skipped(storage):
    runner = ActionRunner(make_ctx(storage))
    with mock.patch("requests.post") as post:
        assert runner.dispatch(make_event(storage), ["webhook"])[0] == {"skipped": True}
    post.assert_not_called()


def test_sound_never_crashes(storage):
    runner = ActionRunner(make_ctx(storage))
    with mock.patch.object(sound_mod.shutil, "which", return_value=None), \
            mock.patch.object(sound_mod.sys, "platform", "linux"):
        assert runner.dispatch(make_event(storage), ["sound"])[0] == {"method": "bell"}
    with mock.patch.object(sound_mod.subprocess, "Popen", side_effect=OSError("no audio")), \
            mock.patch.object(sound_mod.shutil, "which", return_value="/usr/bin/paplay"), \
            mock.patch.object(sound_mod.os.path, "exists", return_value=True), \
            mock.patch.object(sound_mod.sys, "platform", "linux"):
        assert sound_mod.beep() == "bell"


def test_sound_uses_winsound_on_windows():
    fake = mock.MagicMock()
    with mock.patch.object(sound_mod.sys, "platform", "win32"), mock.patch.dict("sys.modules", {"winsound": fake}):
        assert sound_mod.beep(800, 200) == "winsound"
    fake.Beep.assert_called_once_with(800, 200)


def test_failing_action_does_not_break_others(storage):
    runner = ActionRunner(make_ctx(storage))
    with mock.patch.object(REGISTRY["snapshot"], "run", side_effect=RuntimeError("disk full")):
        results = runner.dispatch(make_event(storage), ["snapshot", "log"])
    assert results == [None, None]


def test_clip_action_records_pre_and_post_buffer(storage):
    clips = ClipManager(pre_seconds=1.0, post_seconds=1.0, run_async=lambda fn: fn())
    runner = ActionRunner(make_ctx(storage, clips=clips))
    t0 = 1000.0
    frame = np.zeros((96, 128, 3), np.uint8)

    def jpg(i):
        f = frame.copy()
        cv2.putText(f, str(i), (10, 50), cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2)
        return cv2.imencode(".jpg", f)[1].tobytes()

    for i in range(15):  # 1.5 s at 10 fps -> only the last ~1 s is kept
        clips.push(jpg(i), t0 + i * 0.1)
    ev = make_event(storage)
    with mock.patch("time.time", return_value=t0 + 1.4):
        runner.dispatch(ev, ["clip"])
    assert clips.active == 1
    for i in range(15, 30):
        clips.push(jpg(i), t0 + i * 0.1)
    assert clips.active == 0
    clip_rel = storage.get_event(ev.event_id)["clip"]
    assert clip_rel and clip_rel.endswith(".mp4")
    cap = cv2.VideoCapture(str(storage.data_dir / clip_rel))
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    cap.release()
    assert 18 <= n <= 22  # ~1 s before + ~1 s after at 10 fps


def test_clip_flush_on_shutdown(tmp_path):
    clips = ClipManager(pre_seconds=1, post_seconds=10, run_async=lambda fn: fn())
    jpg = cv2.imencode(".jpg", np.zeros((64, 64, 3), np.uint8))[1].tobytes()
    for i in range(5):
        clips.push(jpg, 10 + i * 0.1)
    done = []
    clips.request(tmp_path / "c.mp4", done.append, now=10.5)
    clips.flush()
    assert done == [True] and (tmp_path / "c.mp4").stat().st_size > 0


def test_write_video_h264(tmp_path):
    frames = [np.full((101, 131, 3), i * 10, np.uint8) for i in range(10)]  # odd size on purpose
    assert write_video(tmp_path / "x.mp4", frames, 10)
    cap = cv2.VideoCapture(str(tmp_path / "x.mp4"))
    assert cap.isOpened() and int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) == 10
    cap.release()
    assert not write_video(tmp_path / "y.mp4", [], 10)


def test_write_video_falls_back_without_ffmpeg(tmp_path):
    frames = [np.zeros((64, 64, 3), np.uint8)] * 5
    with mock.patch.dict("sys.modules", {"imageio_ffmpeg": None}):
        assert write_video(tmp_path / "z.mp4", frames, 10)
    assert (tmp_path / "z.mp4").stat().st_size > 0
