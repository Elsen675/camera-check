# camera-check — Kamera Nəzarət Sistemi

Real-time camera monitoring: YOLO (ultralytics, `yolo11n.pt`) + ByteTrack detects and tracks people, cars,
animals…; a FastAPI dashboard shows the live annotated stream, counters, event log, gallery, zone editor and
settings (UI in Azerbaijani); configurable rules trigger snapshots, clips, Telegram messages, sounds and webhooks.

Works with a webcam (`source: 0`), an IP camera (`source: rtsp://…`), a video file or `source: mock` —
switching is a one-line change in `config.yaml`.

**Quick start (Windows):** install Python 3.11+ ("Add to PATH"), double-click `run.bat` →
http://localhost:8000 opens. Linux/macOS: `./run.sh`.

- 📘 User guide (Azerbaijani): [docs/README_AZ.md](docs/README_AZ.md)
- 🧭 Design decisions: [docs/DECISIONS.md](docs/DECISIONS.md)
- 📋 Spec: [docs/SPEC.md](docs/SPEC.md)

```
app/            main.py (FastAPI + entry point), capture.py, detector.py, pipeline.py, zones.py, rules.py,
                storage.py (SQLite), clips.py, drawing.py, config.py, actions/ (plugins), web/ (HTML/CSS/JS)
config.yaml     all settings (config.example.yaml = commented reference)
.env.example    Telegram token/chat id, optional dashboard password
tests/          pytest suite (no camera needed); tests/assets/make_sample.py builds the sample video
```

Tests: `pip install -r requirements-dev.txt && python -m pytest`
