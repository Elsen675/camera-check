"""API tests with FastAPI's TestClient (pipeline on the mock source + fake detector)."""

import base64
import time

import pytest
import yaml
from fastapi.testclient import TestClient

from app.capture import MockSource
from app.main import create_app
from app.pipeline import Pipeline
from tests.conftest import FakeDetector, det


@pytest.fixture
def client_factory(make_cm, storage):
    clients = []

    def factory(env=None, **cfg):
        cm = make_cm(**cfg)
        fd = FakeDetector(lambda i, f: [det("person", (100, 100, 200, 400), 1)])
        pipeline = Pipeline(cm, storage, detector_factory=lambda c: fd, source_factory=lambda c: MockSource(fps=30),
                            env=env or {})
        app = create_app(cm, storage=storage, pipeline=pipeline, env=env or {})
        client = TestClient(app)
        client.__enter__()  # runs lifespan -> starts the pipeline
        clients.append(client)
        client.cm, client.pipeline, client.storage = cm, pipeline, storage
        return client

    yield factory
    for c in clients:
        c.__exit__(None, None, None)


def wait_until(cond, timeout=10):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


def test_index_and_static(client_factory):
    c = client_factory()
    r = c.get("/")
    assert r.status_code == 200 and "Kamera Nəzarət" in r.text and "/static/app.js" in r.text
    assert c.get("/static/app.js").status_code == 200
    assert c.get("/static/style.css").status_code == 200


def test_status(client_factory):
    c = client_factory()
    assert wait_until(lambda: c.get("/api/status").json()["frames_processed"] > 2)
    s = c.get("/api/status").json()
    assert s["connected"] is True and s["source"] == "mock" and s["model"] == "yolo11n.pt"
    assert s["counts"] == {"person": 1} and s["counts_labels"] == {"person": "insan"}
    for key in ("fps", "state", "device", "events_today", "alerts_today", "uptime"):
        assert key in s


def test_video_feed_and_frame(client_factory):
    c = client_factory()
    assert wait_until(lambda: c.pipeline.get_jpeg()[1] is not None)
    with c.stream("GET", "/video_feed?frames=2") as r:
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("multipart/x-mixed-replace")
        body = b"".join(r.iter_bytes())
    assert body.count(b"--frame") == 2 and b"\xff\xd8" in body
    r = c.get("/api/frame.jpg")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and r.content[:2] == b"\xff\xd8"
    assert c.get("/api/frame.jpg?raw=1").status_code == 200


def test_events_endpoint(client_factory):
    c = client_factory(event_min_frames=1)
    assert wait_until(lambda: c.storage.count_events() > 0)
    data = c.get("/api/events").json()
    assert data["total"] >= 1
    ev = data["items"][0]
    assert ev["class_name"] == "person" and ev["label"] == "insan" and "time" in ev
    assert c.get(f"/api/events/{ev['id']}").json()["id"] == ev["id"]
    assert c.get("/api/events/99999").status_code == 404
    assert c.get("/api/events?class_name=car").json()["total"] == 0
    today = time.strftime("%Y-%m-%d")
    assert c.get(f"/api/events?date={today}").json()["total"] >= 1
    assert c.get("/api/events?date=2001-01-01").json()["total"] == 0
    assert c.get("/api/events?date=yesterday").status_code == 400
    assert c.get("/api/events?kind=bogus").status_code == 400
    # thumbnail is served
    thumb = ev["thumbnail"]
    assert c.get(f"/media/{thumb}").status_code == 200


def test_rule_creates_snapshot_and_gallery(client_factory):
    c = client_factory(event_min_frames=1, rules=[{"name": "insan", "classes": ["person"], "actions": ["snapshot"]}])
    assert wait_until(lambda: c.get("/api/media/snapshots").json()["items"])
    item = c.get("/api/media/snapshots").json()["items"][0]
    r = c.get(f"/media/{item['path']}")
    assert r.status_code == 200 and r.content[:2] == b"\xff\xd8"
    rule_ev = c.get("/api/events?kind=rule").json()["items"][0]
    assert rule_ev["rule"] == "insan"
    assert wait_until(lambda: c.get(f"/api/events/{rule_ev['id']}").json()["snapshot"])
    assert c.delete(f"/api/media/snapshots/{item['name']}").json() == {"ok": True}
    assert c.delete(f"/api/media/snapshots/{item['name']}").status_code == 404
    assert c.get("/api/media/other").status_code == 404
    assert c.get("/media/snapshots/..%2Fevents.db").status_code == 404


def test_config_and_settings(client_factory):
    c = client_factory()
    cfg = c.get("/api/config").json()
    assert cfg["config"]["source"] == "mock" and "person" in cfg["coco_classes"]
    assert "telegram" in cfg["actions"] and cfg["telegram_configured"] is False
    r = c.put("/api/settings", json={"confidence": 0.65, "classes_of_interest": ["person", "car", "chair"]})
    assert r.status_code == 200
    saved = yaml.safe_load(c.cm.path.read_text(encoding="utf-8"))
    assert saved["confidence"] == 0.65 and "chair" in saved["classes_of_interest"]
    r = c.put("/api/settings", json={"confidence": 3})
    assert r.status_code == 400 and r.json()["detail"]["errors"]
    r = c.put("/api/settings", json={"server": {"lan_access": True}})
    assert r.status_code == 400


def test_switch_source_with_one_setting(client_factory):
    c = client_factory()
    r = c.put("/api/settings", json={"source": "rtsp://user:pw@192.168.1.64:554/stream1"})
    assert r.status_code == 200
    assert c.cm.config.source == "rtsp://user:pw@192.168.1.64:554/stream1"
    assert c.pipeline._restart_capture.is_set() or c.pipeline.capture.description.startswith("rtsp://user:***@")


def test_rules_validate_and_save(client_factory):
    c = client_factory()
    good = "- name: gecə insan\n  classes: [person]\n  time: '22:00-06:00'\n  actions: [snapshot, sound]\n"
    assert c.post("/api/rules/validate", json={"yaml": good}).json() == {"ok": True, "errors": [], "count": 1}
    bad = c.post("/api/rules/validate", json={"yaml": "- name: x\n  zone: yox\n"}).json()
    assert bad["ok"] is False and "zona yoxdur" in bad["errors"][0]
    assert c.post("/api/rules/validate", json={"yaml": "- [broken"}).json()["ok"] is False
    r = c.put("/api/rules", json={"yaml": good})
    assert r.status_code == 200 and "gecə insan" in r.json()["rules_yaml"]
    assert [x.name for x in c.pipeline.rules.rules] == ["gecə insan"]
    assert c.put("/api/rules", json={"yaml": "- name: x\n  actions: [nuke]\n"}).status_code == 400


def test_zones_crud(client_factory):
    c = client_factory()
    pts = [[0.1, 0.5], [0.4, 0.5], [0.4, 0.9]]
    r = c.post("/api/zones", json={"name": "həyət", "points": pts, "color": "#ff0000"})
    assert r.status_code == 200 and r.json()["items"][0]["name"] == "həyət"
    # same name replaces
    r = c.post("/api/zones", json={"name": "həyət", "points": pts + [[0.1, 0.9]]})
    assert len(r.json()["items"]) == 1 and len(r.json()["items"][0]["points"]) == 4
    assert c.post("/api/zones", json={"name": "x", "points": [[0, 0], [1, 1]]}).status_code == 400
    assert c.post("/api/zones", json={"name": "", "points": pts}).status_code == 400
    # a zone used by a rule cannot be deleted
    c.put("/api/rules", json={"yaml": "- name: r\n  zone: həyət\n"})
    r = c.delete("/api/zones/həyət")
    assert r.status_code == 400 and "zona yoxdur" in r.json()["detail"]["errors"][0]
    c.put("/api/rules", json={"yaml": "[]"})
    assert c.delete("/api/zones/həyət").json() == {"items": []}
    assert c.delete("/api/zones/həyət").status_code == 404
    saved = yaml.safe_load(c.cm.path.read_text(encoding="utf-8"))
    assert saved["zones"] == []


def test_test_endpoints(client_factory):
    c = client_factory()
    r = c.post("/api/test/telegram").json()
    assert r["ok"] is False and r["result"] == {"skipped": True}
    r = c.post("/api/test/snapshot").json()
    assert r["ok"] is True and r["result"]["snapshot"].startswith("snapshots/")
    assert c.post("/api/test/clip").status_code == 404


def test_password_protection(client_factory):
    c = client_factory(env={"DASHBOARD_PASSWORD": "gizli"})
    r = c.get("/api/status")
    assert r.status_code == 401 and "Basic" in r.headers["www-authenticate"]
    assert c.get("/media/snapshots/x.jpg").status_code == 401
    bad = base64.b64encode(b"admin:wrong").decode()
    assert c.get("/api/status", headers={"Authorization": f"Basic {bad}"}).status_code == 401
    good = base64.b64encode(b"admin:gizli").decode()
    assert c.get("/api/status", headers={"Authorization": f"Basic {good}"}).status_code == 200
    assert c.get("/api/config", auth=("admin", "gizli")).json()["password_enabled"] is True


def test_no_password_by_default(client_factory):
    c = client_factory()
    assert c.get("/api/status").status_code == 200
