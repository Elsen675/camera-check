"""FastAPI dashboard + API, and the program entry point (``python -m app.main``)."""

from __future__ import annotations

import argparse
import asyncio
import base64
import datetime as dt
import logging
import logging.handlers
import os
import secrets
import threading
import time
import webbrowser
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware

from .actions import ActionEvent
from .config import (COCO_CLASSES, DEFAULT_CONFIG_PATH, KNOWN_ACTIONS, PROJECT_ROOT, ConfigError, ConfigManager,
                     parse_rules_yaml, rules_to_yaml)
from .pipeline import Pipeline
from .storage import MEDIA_DIRS, Storage

log = logging.getLogger("app")
WEB_DIR = Path(__file__).resolve().parent / "web"

SETTINGS_KEYS = {"source", "confidence", "fps_limit", "frame_width", "model", "classes_of_interest",
                 "class_names_az", "show_other_classes", "device", "imgsz", "loop_video"}


class BasicAuthMiddleware(BaseHTTPMiddleware):
    """Optional HTTP Basic auth (enabled when DASHBOARD_PASSWORD is set in .env)."""

    def __init__(self, app, username: str, password: str):
        super().__init__(app)
        self.username, self.password = username, password

    async def dispatch(self, request: Request, call_next):
        header = request.headers.get("authorization", "")
        if header.lower().startswith("basic "):
            try:
                user, _, pwd = base64.b64decode(header[6:]).decode("utf-8").partition(":")
            except (ValueError, UnicodeDecodeError):
                user, pwd = "", ""
            if secrets.compare_digest(user.encode(), self.username.encode()) and \
                    secrets.compare_digest(pwd.encode(), self.password.encode()):
                return await call_next(request)
        return Response("Giriş tələb olunur", status_code=401,
                        headers={"WWW-Authenticate": 'Basic realm="Kamera", charset="UTF-8"'})


def _config_error(exc: ConfigError) -> HTTPException:
    return HTTPException(status_code=400, detail={"errors": exc.errors})


def create_app(config_manager: ConfigManager | None = None, *, storage: Storage | None = None,
               pipeline: Pipeline | None = None, start_pipeline: bool = True,
               env: dict[str, str] | None = None) -> FastAPI:
    env = dict(os.environ) if env is None else env
    cm = config_manager or ConfigManager(DEFAULT_CONFIG_PATH)
    storage = storage or Storage(cm.config.data_path())
    pipeline = pipeline or Pipeline(cm, storage, env=env)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if start_pipeline:
            pipeline.start()
        try:
            yield
        finally:
            if start_pipeline:
                await asyncio.to_thread(pipeline.stop)

    app = FastAPI(title="Kamera Nəzarət Sistemi", lifespan=lifespan, docs_url="/api/docs", redoc_url=None)
    app.state.config_manager = cm
    app.state.storage = storage
    app.state.pipeline = pipeline

    password = (env.get("DASHBOARD_PASSWORD") or "").strip()
    if password:
        app.add_middleware(BasicAuthMiddleware, username=(env.get("DASHBOARD_USER") or "admin").strip(),
                           password=password)

    app.mount("/static", StaticFiles(directory=WEB_DIR / "static"), name="static")

    # ------------------------------------------------------------ pages
    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(WEB_DIR / "index.html", headers={"Cache-Control": "no-cache"})

    # ------------------------------------------------------------ live
    @app.get("/video_feed", include_in_schema=False)
    async def video_feed(request: Request, frames: int = Query(0, ge=0)):
        """MJPEG stream. ``frames`` > 0 stops after that many frames (used by tests)."""

        async def gen():
            last, sent = -1, 0
            while True:
                seq, jpg = pipeline.get_jpeg()
                if jpg is not None and seq != last:
                    last = seq
                    sent += 1
                    yield (b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                           + str(len(jpg)).encode() + b"\r\n\r\n" + jpg + b"\r\n")
                    if frames and sent >= frames:
                        return
                server = getattr(request.app.state, "server", None)
                if (server is not None and server.should_exit) or await request.is_disconnected():
                    return
                await asyncio.sleep(0.03)

        return StreamingResponse(gen(), media_type="multipart/x-mixed-replace; boundary=frame",
                                 headers={"Cache-Control": "no-cache, no-store", "X-Accel-Buffering": "no"})

    @app.get("/api/frame.jpg")
    def frame_jpg(raw: bool = False):
        data = pipeline.get_raw_jpeg() if raw else pipeline.get_jpeg()[1]
        if data is None:
            raise HTTPException(404, "Hələ kadr yoxdur")
        return Response(data, media_type="image/jpeg", headers={"Cache-Control": "no-store"})

    @app.get("/api/status")
    def status():
        st = pipeline.status()
        today = dt.date.today()
        st["events_today"] = storage.count_events(date=today)
        st["alerts_today"] = storage.count_events(date=today, kind="rule")
        st["time"] = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        return st

    # ------------------------------------------------------------ events & media
    @app.get("/api/events")
    def events(class_name: str | None = None, date: str | None = None, kind: str | None = None,
               rule: str | None = None, limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0)):
        try:
            if date:
                dt.date.fromisoformat(date)
        except ValueError:
            raise HTTPException(400, "Tarix YYYY-MM-DD formatında olmalıdır") from None
        if kind and kind not in ("detection", "rule"):
            raise HTTPException(400, "kind: detection və ya rule")
        items = storage.list_events(class_name=class_name or None, date=date or None, kind=kind or None,
                                    rule=rule or None, limit=limit, offset=offset)
        total = storage.count_events(class_name=class_name or None, date=date or None, kind=kind or None,
                                     rule=rule or None)
        return {"items": items, "total": total}

    @app.get("/api/events/{event_id}")
    def event(event_id: int):
        ev = storage.get_event(event_id)
        if ev is None:
            raise HTTPException(404, "Hadisə tapılmadı")
        return ev

    @app.get("/api/media/{kind}")
    def media_list(kind: str, limit: int = Query(100, ge=1, le=1000)):
        if kind not in ("snapshots", "clips"):
            raise HTTPException(404, "Naməlum növ")
        return {"items": storage.list_media(kind, limit)}

    @app.delete("/api/media/{kind}/{name}")
    def media_delete(kind: str, name: str):
        if kind not in ("snapshots", "clips") or not storage.delete_media(kind, name):
            raise HTTPException(404, "Fayl tapılmadı")
        return {"ok": True}

    @app.get("/media/{kind}/{name}", include_in_schema=False)
    def media_file(kind: str, name: str):
        if kind not in MEDIA_DIRS or "/" in name or "\\" in name or name.startswith("."):
            raise HTTPException(404)
        path = storage.media_dir(kind) / name
        if not path.is_file():
            raise HTTPException(404)
        return FileResponse(path)

    # ------------------------------------------------------------ config
    def config_payload() -> dict[str, Any]:
        cfg = cm.config
        return {
            "config": cfg.model_dump(mode="json"),
            "rules_yaml": rules_to_yaml(cfg.rules),
            "coco_classes": COCO_CLASSES,
            "actions": sorted(KNOWN_ACTIONS),
            "telegram_configured": bool(env.get("TELEGRAM_BOT_TOKEN") and env.get("TELEGRAM_CHAT_ID")),
            "password_enabled": bool(password),
        }

    @app.get("/api/config")
    def get_config():
        return config_payload()

    @app.put("/api/settings")
    def put_settings(body: dict[str, Any] = Body(...)):
        unknown = set(body) - SETTINGS_KEYS
        if unknown:
            raise HTTPException(400, detail={"errors": [f"dəyişdirilə bilməyən sahə: {', '.join(sorted(unknown))}"]})
        try:
            cm.update(body)
        except ConfigError as exc:
            raise _config_error(exc) from None
        return config_payload()

    @app.post("/api/rules/validate")
    def validate_rules(body: dict[str, Any] = Body(...)):
        try:
            rules = parse_rules_yaml(str(body.get("yaml", "")), cm.config)
        except ConfigError as exc:
            return {"ok": False, "errors": exc.errors}
        return {"ok": True, "errors": [], "count": len(rules)}

    @app.put("/api/rules")
    def put_rules(body: dict[str, Any] = Body(...)):
        try:
            rules = parse_rules_yaml(str(body.get("yaml", "")), cm.config)
            cm.update({"rules": [r.model_dump(mode="json") for r in rules]})
        except ConfigError as exc:
            raise _config_error(exc) from None
        return config_payload()

    @app.get("/api/zones")
    def get_zones():
        return {"items": [z.model_dump(mode="json") for z in cm.config.zones]}

    @app.post("/api/zones")
    def save_zone(body: dict[str, Any] = Body(...)):
        zones = [z.model_dump(mode="json") for z in cm.config.zones]
        name = str(body.get("name", "")).strip()
        new = {"name": name, "points": body.get("points") or [], "color": body.get("color") or "#00c8ff"}
        zones = [z for z in zones if z["name"] != name] + [new]
        try:
            cm.update({"zones": zones})
        except ConfigError as exc:
            raise _config_error(exc) from None
        return get_zones()

    @app.delete("/api/zones/{name}")
    def delete_zone(name: str):
        zones = [z.model_dump(mode="json") for z in cm.config.zones]
        if not any(z["name"] == name for z in zones):
            raise HTTPException(404, "Zona tapılmadı")
        try:
            cm.update({"zones": [z for z in zones if z["name"] != name]})
        except ConfigError as exc:
            raise _config_error(exc) from None
        return get_zones()

    # ------------------------------------------------------------ action tests
    @app.post("/api/test/{action}")
    def test_action(action: str):
        if action not in ("telegram", "sound", "webhook", "snapshot"):
            raise HTTPException(404, "Bu əməliyyat test edilə bilməz")
        import cv2
        import numpy as np

        data = pipeline.get_jpeg()[1]
        frame = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR) if data else None
        if frame is None:
            frame = np.zeros((360, 640, 3), np.uint8)
        event_id = storage.add_event(kind="rule", rule="test", class_name="test", label="test", confidence=1.0,
                                     actions=[action])
        ev = ActionEvent(event_id=event_id, ts=time.time(), rule="Test", cls_name="test", label="test",
                         confidence=1.0, track_id=None, zone=None, frame=frame)
        result = pipeline.actions.run_one(action, {}, ev)
        return {"ok": result is not None and not (result or {}).get("skipped") and (result or {}).get("sent", True),
                "result": result}

    return app


# ---------------------------------------------------------------------- entry point
def setup_logging(data_dir: Path) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s", "%H:%M:%S")
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    console = logging.StreamHandler()
    console.setFormatter(fmt)
    file_h = logging.handlers.RotatingFileHandler(data_dir / "app.log", maxBytes=2_000_000, backupCount=3,
                                                  encoding="utf-8")
    file_h.setFormatter(fmt)
    root.handlers[:] = [console, file_h]
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Kamera Nəzarət Sistemi")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG_PATH), help="config.yaml yolu")
    parser.add_argument("--source", help="config-dəki source-u müvəqqəti əvəz et (məs. 0, mock, video.mp4)")
    parser.add_argument("--no-browser", action="store_true", help="brauzeri avtomatik açma")
    parser.add_argument("--port", type=int, help="port (default: config)")
    args = parser.parse_args(argv)

    try:
        from dotenv import load_dotenv

        load_dotenv(PROJECT_ROOT / ".env")
    except ImportError:  # pragma: no cover
        pass

    os.chdir(PROJECT_ROOT)  # model downloads and relative paths land in the project folder
    try:
        cm = ConfigManager(args.config)
    except ConfigError as exc:
        print("config.yaml səhvdir:")
        for e in exc.errors:
            print("  -", e)
        raise SystemExit(2) from None
    cfg = cm.config
    if args.source is not None:
        cfg = cm.override({"source": args.source})
    setup_logging(cfg.data_path())

    host, port = cfg.host(), args.port or cfg.server.port
    if cfg.server.lan_access and not os.environ.get("DASHBOARD_PASSWORD"):
        log.warning("lan_access is on but DASHBOARD_PASSWORD is empty: anyone on your network can open the panel")
    app = create_app(cm)
    url = f"http://localhost:{port}"
    log.info("Dashboard: %s", url)
    if cfg.server.lan_access:
        import socket

        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect(("10.255.255.255", 1))
                log.info("From your phone (same Wi-Fi): http://%s:%d", s.getsockname()[0], port)
        except OSError:
            pass
    if cfg.server.open_browser and not args.no_browser:
        threading.Timer(2.0, lambda: webbrowser.open(url)).start()

    import uvicorn

    server = uvicorn.Server(uvicorn.Config(app, host=host, port=port, log_level="warning",
                                           timeout_graceful_shutdown=3))
    app.state.server = server  # lets open MJPEG streams end promptly on Ctrl+C
    try:
        server.run()
    except KeyboardInterrupt:
        pass
    log.info("Stopped")


if __name__ == "__main__":
    main()
