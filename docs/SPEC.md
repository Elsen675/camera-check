# Kamera Nəzarət Sistemi — Project Spec

## 1. Goal
A camera-based monitoring app that detects objects (people, cars, animals, etc.) in real time, shows them on a live dashboard with labelled boxes, logs events, and runs configurable actions (alerts, snapshots, clips) when rules match.

Owner runs it on a **Windows laptop** with an ordinary USB/built-in webcam (brand unknown). Later an outdoor IP camera (RTSP) may be added. The code must work with **any** of these without code changes — only config.

You (Claude Code) are building this in a cloud environment **with no camera attached**. Build everything, and test it with sample videos/images and a mock source. Do not ask the owner questions — make sensible decisions and document them in `docs/DECISIONS.md`.

## 2. Stack
- Python 3.11+
- `ultralytics` (YOLO, nano model by default, e.g. `yolo11n.pt`; model name configurable) with built-in tracking (ByteTrack) so the same object isn't counted repeatedly
- `opencv-python` for capture and drawing
- `FastAPI` + `uvicorn` for the dashboard and API
- Plain HTML/CSS/vanilla JS frontend served by FastAPI (no build step)
- `SQLite` for event log
- `PyYAML` for config, `python-dotenv` for secrets
- `pytest` for tests

## 3. Video sources (config-driven)
`config.yaml` → `source:`
- `0`, `1`, … → local webcam index (default `0`)
- `rtsp://...` / `http://...` → IP camera stream
- path to `.mp4` → video file (used for tests/demo)
- `mock` → generated frames, for running without any camera

Auto-reconnect if the stream drops (retry with backoff, log it). Resize frames to a configurable width (default 960) before inference for speed. Configurable `confidence` (default 0.5) and `fps_limit` (default 10).

## 4. Detection
- Detect all COCO classes, but `classes_of_interest` in config filters what counts (default: person, car, truck, bus, motorcycle, bicycle, dog, cat, bird).
- Display names in Azerbaijani (insan, maşın, yük maşını, avtobus, motosiklet, velosiped, it, pişik, quş) via a mapping in config; fall back to English name.
- Use tracking IDs; an "event" = a new track ID of an interesting class appearing (not every frame).

## 5. Zones
- Optional polygon zones in config (e.g. `darvaza`, `həyət`) in normalized coordinates (0–1).
- An object is "in zone" if the bottom-center of its box is inside the polygon.
- Zones drawn semi-transparent on the live view.
- Dashboard has a simple zone editor: click points on a frozen frame, name it, save → writes to config.

## 6. Rules & actions
Rules in `config.yaml`, e.g.:
```yaml
rules:
  - name: gecə insan darvazada
    classes: [person]
    zone: darvaza          # optional
    time: "22:00-06:00"    # optional
    min_seconds: 2         # object must persist this long
    cooldown: 60           # seconds before same rule fires again
    actions: [snapshot, clip, telegram, sound]
```
Actions (each a small plugin class in `app/actions/`, easy to add more):
- `snapshot` — save annotated JPG to `data/snapshots/`
- `clip` — save ~10s MP4 (5s pre-buffer + 5s after) to `data/clips/`
- `telegram` — send photo + caption via Bot API; token and chat_id from `.env`; skip gracefully with a warning if not set
- `sound` — play a beep on the host (cross-platform, no crash if unavailable)
- `webhook` — POST JSON to a URL (for future smart relays / lights)
- `log` — always on: write event to SQLite

## 7. Dashboard (http://localhost:8000)
UI text in Azerbaijani. Dark, clean, mobile-friendly (owner will check it from the phone on the same Wi-Fi).
- Live MJPEG stream with boxes, labels ("insan 92%"), track IDs, zones
- Live counters per class currently in view
- Event list (latest first) with thumbnail, time, class, zone, rule; filter by class/date
- Snapshot/clip gallery
- Settings page: source, confidence, classes on/off, rules (edit YAML in a textarea with validation)
- Status bar: FPS, source connected/disconnected, model name
- Optional simple password (from `.env`), off by default; bind to `0.0.0.0` only if enabled in config

## 8. Structure
```
app/
  main.py          # FastAPI app, startup
  capture.py       # sources + reconnect
  detector.py      # YOLO + tracking
  zones.py
  rules.py
  actions/
  storage.py       # SQLite
  web/             # templates + static
config.yaml
.env.example
requirements.txt
run.bat            # Windows: create venv if missing, install, start
run.sh
tests/
  assets/          # small sample video/images (generate or download a tiny public-domain clip; if download fails, synthesize test frames)
docs/
  SPEC.md
  DECISIONS.md
  README_AZ.md     # setup + usage guide in Azerbaijani, step by step, for a beginner
```

## 9. Performance
Must run smoothly on a normal laptop CPU (no GPU required): nano model, frame skipping, inference in a background thread separate from the web server. Use GPU automatically if available.

## 10. Testing (no camera in cloud)
- Unit tests: zone math, rule matching (time windows, cooldown, min_seconds), config validation, actions with mocks (Telegram mocked)
- Integration test: run pipeline on the sample video for a few seconds, assert at least one detection and one logged event
- API tests for main endpoints with FastAPI TestClient
- All tests must pass before finishing.

## 11. Done when
- `run.bat` on Windows starts everything and opens the dashboard with webcam `0`
- Switching to an IP camera = changing one line in `config.yaml`
- Tests pass, code committed with clear messages
- `docs/README_AZ.md` explains: install, first run, adding zones, setting up a Telegram bot, adding an IP camera later, and what to buy for outdoor use (IR night vision, waterproof, RTSP support)

## 12. Privacy note (include in README_AZ)
Remind the owner to point an outdoor camera at their own property and avoid filming neighbours' private areas.
