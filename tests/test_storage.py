import datetime as dt
import os
import time

from app.storage import Storage


def test_add_list_filter(storage: Storage):
    today = dt.datetime.now()
    yesterday = today - dt.timedelta(days=1)
    storage.add_event(kind="detection", ts=yesterday.timestamp(), class_name="car", label="maşın", track_id=1)
    storage.add_event(kind="detection", ts=today.timestamp(), class_name="person", label="insan", track_id=2,
                      confidence=0.91234, zone="darvaza")
    eid = storage.add_event(kind="rule", ts=today.timestamp() + 1, class_name="person", label="insan", rule="r1",
                            actions=["snapshot", "log"])
    items = storage.list_events()
    assert [e["id"] for e in items] == [eid, 2, 1]  # latest first
    assert items[0]["actions"] == ["snapshot", "log"] and items[0]["rule"] == "r1"
    assert items[1]["confidence"] == 0.9123
    assert len(storage.list_events(class_name="person")) == 2
    assert len(storage.list_events(kind="rule")) == 1
    assert [e["class_name"] for e in storage.list_events(date=yesterday.date().isoformat())] == ["car"]
    assert storage.count_events(date=today.date()) == 2
    assert storage.list_events(limit=1, offset=1)[0]["id"] == 2
    assert storage.class_counts() == {"car": 1, "person": 1}


def test_update_and_get(storage: Storage):
    eid = storage.add_event(kind="rule", class_name="dog")
    storage.update_event(eid, snapshot="snapshots/a.jpg", clip="clips/a.mp4")
    ev = storage.get_event(eid)
    assert ev["snapshot"] == "snapshots/a.jpg" and ev["clip"] == "clips/a.mp4"
    assert storage.get_event(9999) is None


def test_media_list_delete(storage: Storage):
    folder = storage.media_dir("snapshots")
    (folder / "a.jpg").write_bytes(b"x")
    (folder / "notes.txt").write_bytes(b"x")
    eid = storage.add_event(kind="rule", snapshot="snapshots/a.jpg")
    items = storage.list_media("snapshots")
    assert [m["name"] for m in items] == ["a.jpg"] and items[0]["path"] == "snapshots/a.jpg"
    assert storage.delete_media("snapshots", "../events.db") is False
    assert storage.delete_media("snapshots", "a.jpg") is True
    assert storage.get_event(eid)["snapshot"] is None
    assert storage.list_media("snapshots") == []


def test_cleanup(storage: Storage):
    old_ts = time.time() - 40 * 86400
    storage.add_event(kind="detection", ts=old_ts)
    storage.add_event(kind="detection")
    old_file = storage.media_dir("clips") / "old.mp4"
    old_file.write_bytes(b"x")
    os.utime(old_file, (old_ts, old_ts))
    new_file = storage.media_dir("clips") / "new.mp4"
    new_file.write_bytes(b"x")
    assert storage.cleanup(0) == 0
    assert storage.cleanup(30) == 1
    assert not old_file.exists() and new_file.exists()
    assert storage.count_events() == 1
