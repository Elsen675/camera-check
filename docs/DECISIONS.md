# Design decisions

The spec asked for sensible choices without questions to the owner. These are the choices made and why.

## Runtime & architecture

| Topic | Decision | Why |
|---|---|---|
| Threads | 1 capture thread (per source) → 1 processing thread → small action thread pool; the FastAPI/uvicorn server runs in the main thread | Inference never blocks the web server; slow actions (Telegram, webhook, clip encoding) never stall video |
| Frame skipping | The capture thread keeps **only the newest frame**; processing takes the latest frame at most `fps_limit` times/s | No growing lag on a slow CPU; live sources are drained so there is no buffering delay |
| Video files | Played back in real time (paced to the file's FPS) and looped (`loop_video: true`) | A file behaves like a camera for demos/tests |
| Reconnect | Failed open → exponential backoff 1, 2, 4 … 30 s; dropped stream (5 failed reads) → reconnect; every attempt is logged | Spec requirement; works the same for webcams and RTSP |
| Webcam backend on Windows | `CAP_DSHOW` first, then `CAP_MSMF` (`webcam_backend: auto`) | MSMF can take 10–30 s to open many webcams; DirectShow is fast and works with almost every USB/built-in camera |
| RTSP | Forced TCP transport, 10 s open/read timeouts | UDP over Wi-Fi often gives grey/smeared frames |
| Model loading | In a background thread; video is shown while the model loads; a load failure is shown in the status bar and video keeps working | First run downloads `yolo11n.pt`; the dashboard should not look dead meanwhile |
| GPU | `device: auto` → `cuda:0` if `torch.cuda.is_available()`, else CPU; FP16 on CUDA | Spec: "use GPU automatically if available". The default pip install of torch on Windows is CPU-only; README_AZ explains how to get the CUDA build |
| Inference size | Frame is resized to `frame_width` (960) for display/zones, model runs at `imgsz` 640 | 960 keeps the stream sharp; 640 is the native YOLO size and fast on CPU |

## Detection, tracking and events

* All 80 COCO classes are detected; only `classes_of_interest` are drawn, counted and can create events (`show_other_classes: true` draws the rest in grey).
* Tracking: ultralytics' built-in ByteTrack (`model.track(persist=True)`). On source/model change the tracker is reset.
* **Event = new track ID of an interesting class**, logged once per track. To avoid one-frame false positives a track must be seen in `event_min_frames` (default 3) processed frames first. A track not seen for `track_forget_seconds` (3 s) is forgotten; if it re-appears later it is a new event.
* Detections without a confirmed track ID are drawn and counted but do not create events.
* Each event row gets a small thumbnail (crop of the object) so the event list is useful at a glance.
* Live counters = interesting objects in the current frame.

## Zones

* Normalized polygon points (0–1), so zones survive resolution / `frame_width` changes and camera swaps.
* "In zone" = bottom-centre of the box (where the object touches the ground) is inside the polygon — ray casting, edges count as inside.
* Zone editor works on a frozen *raw* (un-annotated) frame; saving rewrites `config.yaml` and applies immediately.
* A zone used by a rule cannot be deleted (validation error) — prevents silently broken rules.

## Rules

* `min_seconds`: the condition (class + zone + time window) must hold continuously for the same track; missing detections for a few frames do **not** reset the timer, leaving the zone does.
* `cooldown`: per rule (not per object) — after a rule fires it is silent for `cooldown` seconds for everyone. This matches "seconds before same rule fires again" and prevents alert storms when a group walks in.
* A track fires a rule only once while it keeps meeting the condition; leaving and re-entering can fire again (subject to cooldown).
* Time windows `HH:MM-HH:MM` may wrap midnight; start inclusive, end exclusive; equal start/end = whole day. Local time of the PC.
* Rule `classes: []` = any class of interest. Rules referencing classes outside `classes_of_interest` are rejected (they could never fire).
* `actions` accept plain names or `{name: {params}}`, e.g. `{webhook: {url: ...}}`.

## Actions

* Plugin classes in `app/actions/`, registered by name with `@register`; `KNOWN_ACTIONS` in `config.py` must list them (asserted at import) so config validation stays dependency-free.
* `log` is always on: the pipeline writes the SQLite row **before** running actions, so snapshot/clip can attach their file paths to that row.
* `clip`: rolling pre-buffer of JPEG-encoded annotated frames (≈5 MB instead of ≈80 MB raw for 5 s at 960 px) + `post_seconds` after the trigger, written as **H.264 MP4 via the ffmpeg binary bundled in `imageio-ffmpeg`**. OpenCV's pip wheels cannot write H.264 (no openh264), and `mp4v` MP4s do not play in browsers/phones. If imageio-ffmpeg is missing it falls back to OpenCV `mp4v`. Clip FPS is computed from real frame timestamps so playback speed is correct.
* `telegram`: `sendPhoto` with caption via `requests`; token/chat id only from `.env`; missing → warning logged once and skipped; the token never appears in logs.
* `sound`: `winsound.Beep` on Windows, `afplay` on macOS, `paplay`/`aplay` on Linux, terminal bell as last resort; never raises.
* `webhook`: JSON POST; URL from the rule params or `webhook.url`.
* The settings page has "test" buttons (Telegram, sound, snapshot, webhook) to verify setup.

## Storage

* SQLite `data/events.db` (WAL mode, one connection guarded by a lock). Media in `data/snapshots`, `data/clips`, `data/thumbs`; DB stores paths relative to `data/`.
* Retention: `storage.retention_days` (30) — older events and files are deleted at start-up and every 6 h. `0` keeps everything. Prevents the laptop disk from filling up.
* Files are written with `Path.write_bytes(cv2.imencode(...))` instead of `cv2.imwrite` because `imwrite` fails on non-ASCII paths on Windows (e.g. a user folder named "Əli").

## Dashboard

* One static HTML page with tabs + vanilla JS + CSS (no build step), served by FastAPI. Live view is MJPEG (`multipart/x-mixed-replace`) — works in every browser including iOS Safari, no JS player needed.
* The stream is paused when the tab is hidden or another tab is open (saves phone battery/data).
* Text on video is rendered with a TrueType font through Pillow (Segoe UI/Arial on Windows, DejaVu on Linux) because OpenCV's Hershey fonts can't draw ə, ş, ı, ğ …; rendered label patches are cached. Without any font it falls back to transliteration.
* Settings: basic form (source, model, confidence, FPS, width, classes) + rules YAML textarea with server-side validation (same validator as the config file). Changes apply live: rules/confidence immediately; source/model changes restart capture/model in the background.
* Saving from the dashboard rewrites `config.yaml` with PyYAML, which drops comments. The first save keeps the original as `config.yaml.bak`, and the commented reference copy is `config.example.yaml`.
* `--source` on the command line overrides the source for one run without saving.
* Ctrl+C: open MJPEG streams are closed as soon as uvicorn starts shutting down, so the program exits within ~1 s.

## Security

* Default bind `127.0.0.1` (only this PC). `server.lan_access: true` binds `0.0.0.0` for phones on the same Wi-Fi — a warning is logged if no password is set.
* Optional password: HTTP Basic auth when `DASHBOARD_PASSWORD` is set in `.env` (user `admin` or `DASHBOARD_USER`). Off by default (spec). Basic auth was chosen because it also protects the MJPEG `<img>` stream and media files without any login page or cookies, and phones support it natively. It is not encrypted — fine for a home LAN, not for exposing to the internet (README_AZ says so).
* RTSP passwords are masked in the status bar and logs.
* Media file endpoints reject path separators / dot-files (no path traversal).

## Tests

* No camera in CI: tests use the `mock` source, scripted fake detectors, and a sample video.
* Sample video: downloading a public-domain clip is not possible from the sandbox, so `tests/assets/make_sample.py` **synthesizes** `tests/assets/sample.mp4` (pan/zoom over the two sample photos shipped inside the `ultralytics` package — people and a bus). It is generated on demand by the test fixture and git-ignored (not committing third-party image data); if those photos are missing, synthetic frames are produced.
* The integration test runs the real YOLO11n + ByteTrack pipeline on that video and asserts detections, a logged event, a fired rule, a snapshot and an H.264 clip. It is skipped only if the model weights can't be obtained (offline first run).
* Telegram/webhook use mocked `requests.post`; sound uses mocked platform APIs.

## Things deliberately left out

* No user accounts / HTTPS (home use; documented).
* No multi-camera support in one process (one `source`); running a second copy with another config/port works (`python -m app --config cam2.yaml --port 8001`).
* No automatic Windows service/autostart — README_AZ shows how to put a shortcut to `run.bat` in the Startup folder.
