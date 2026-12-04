"""Configuration: schema, validation, loading and saving of ``config.yaml``.

All runtime behaviour is driven by this file, so switching from a webcam to an
IP camera (or a video file / mock source) is a one-line change of ``source``.
"""

from __future__ import annotations

import logging
import re
import shutil
import threading
from pathlib import Path
from typing import Any, Callable, Union

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

log = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config.yaml"

# The 80 COCO classes the default YOLO models are trained on (index order).
COCO_CLASSES: list[str] = [
    "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck", "boat",
    "traffic light", "fire hydrant", "stop sign", "parking meter", "bench", "bird", "cat", "dog",
    "horse", "sheep", "cow", "elephant", "bear", "zebra", "giraffe", "backpack", "umbrella",
    "handbag", "tie", "suitcase", "frisbee", "skis", "snowboard", "sports ball", "kite",
    "baseball bat", "baseball glove", "skateboard", "surfboard", "tennis racket", "bottle",
    "wine glass", "cup", "fork", "knife", "spoon", "bowl", "banana", "apple", "sandwich", "orange",
    "broccoli", "carrot", "hot dog", "pizza", "donut", "cake", "chair", "couch", "potted plant",
    "bed", "dining table", "toilet", "tv", "laptop", "mouse", "remote", "keyboard", "cell phone",
    "microwave", "oven", "toaster", "sink", "refrigerator", "book", "clock", "vase", "scissors",
    "teddy bear", "hair drier", "toothbrush",
]

DEFAULT_CLASSES = ["person", "car", "truck", "bus", "motorcycle", "bicycle", "dog", "cat", "bird"]

DEFAULT_NAMES_AZ = {
    "person": "insan",
    "car": "maşın",
    "truck": "yük maşını",
    "bus": "avtobus",
    "motorcycle": "motosiklet",
    "bicycle": "velosiped",
    "dog": "it",
    "cat": "pişik",
    "bird": "quş",
}

# Action names that a rule may reference. Kept here (not imported from
# app.actions) so the config module has no heavy imports; app.actions checks
# that every registered plugin is listed in KNOWN_ACTIONS at import time.
KNOWN_ACTIONS = {"log", "snapshot", "clip", "telegram", "sound", "webhook"}

_TIME_RE = re.compile(r"^\s*([01]?\d|2[0-3]):([0-5]\d)\s*-\s*([01]?\d|2[0-3]):([0-5]\d)\s*$")
_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


class ConfigError(ValueError):
    """Raised when a configuration is invalid. ``errors`` is a list of readable messages."""

    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("; ".join(errors))


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ZoneConfig(_Base):
    name: str = Field(min_length=1, max_length=60)
    points: list[tuple[float, float]]
    color: str = "#00c8ff"

    @field_validator("name")
    @classmethod
    def _strip_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("zona adı boş ola bilməz")
        return v

    @field_validator("points")
    @classmethod
    def _check_points(cls, v: list[tuple[float, float]]) -> list[tuple[float, float]]:
        if len(v) < 3:
            raise ValueError("zonanın ən azı 3 nöqtəsi olmalıdır")
        for x, y in v:
            if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0):
                raise ValueError(f"nöqtə ({x}, {y}) 0–1 aralığında olmalıdır (normallaşdırılmış koordinat)")
        return [(round(float(x), 4), round(float(y), 4)) for x, y in v]

    @field_validator("color")
    @classmethod
    def _check_color(cls, v: str) -> str:
        if not _COLOR_RE.match(v):
            raise ValueError("rəng #RRGGBB formatında olmalıdır")
        return v


ActionSpec = Union[str, dict[str, dict[str, Any]]]


class RuleConfig(_Base):
    name: str = Field(min_length=1, max_length=100)
    classes: list[str] = Field(default_factory=list)  # empty = any class of interest
    zone: str | None = None
    time: str | None = None  # "HH:MM-HH:MM", may wrap past midnight
    min_seconds: float = Field(default=0.0, ge=0, le=3600)
    cooldown: float = Field(default=60.0, ge=0, le=86400)
    actions: list[ActionSpec] = Field(default_factory=list)
    enabled: bool = True

    @field_validator("time")
    @classmethod
    def _check_time(cls, v: str | None) -> str | None:
        if v is None or str(v).strip() == "":
            return None
        if not _TIME_RE.match(str(v)):
            raise ValueError('vaxt "SS:DD-SS:DD" formatında olmalıdır, məsələn "22:00-06:00"')
        return str(v).strip()

    @field_validator("actions")
    @classmethod
    def _check_actions(cls, v: list[ActionSpec]) -> list[ActionSpec]:
        for spec in v:
            name, _ = split_action_spec(spec)
            if name not in KNOWN_ACTIONS:
                raise ValueError(f"naməlum əməliyyat '{name}'. Mümkün olanlar: {', '.join(sorted(KNOWN_ACTIONS))}")
        return v


class ClipConfig(_Base):
    pre_seconds: float = Field(default=5.0, ge=0, le=30)
    post_seconds: float = Field(default=5.0, ge=1, le=60)


class WebhookConfig(_Base):
    url: str = ""
    timeout: float = Field(default=5.0, gt=0, le=60)


class SoundConfig(_Base):
    frequency: int = Field(default=1000, ge=37, le=32767)
    duration_ms: int = Field(default=400, ge=50, le=5000)


class TelegramConfig(_Base):
    # Token / chat id come from .env (TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID), never from here.
    timeout: float = Field(default=10.0, gt=0, le=60)


class ServerConfig(_Base):
    port: int = Field(default=8000, ge=1, le=65535)
    lan_access: bool = False  # True -> bind 0.0.0.0 so phones on the same Wi-Fi can connect
    open_browser: bool = True


class StorageConfig(_Base):
    data_dir: str = "data"
    retention_days: int = Field(default=30, ge=0)  # 0 = keep forever


class AppConfig(_Base):
    source: Union[int, str] = 0
    model: str = "yolo11n.pt"
    device: str = "auto"  # auto | cpu | cuda | 0 | mps
    confidence: float = Field(default=0.5, ge=0.01, le=1.0)
    imgsz: int = Field(default=640, ge=160, le=1920)
    frame_width: int = Field(default=960, ge=160, le=3840)
    fps_limit: float = Field(default=10.0, gt=0, le=60)
    loop_video: bool = True
    webcam_backend: str = "auto"  # auto | dshow | msmf | v4l2 | any
    classes_of_interest: list[str] = Field(default_factory=lambda: list(DEFAULT_CLASSES))
    class_names_az: dict[str, str] = Field(default_factory=lambda: dict(DEFAULT_NAMES_AZ))
    show_other_classes: bool = False
    event_min_frames: int = Field(default=3, ge=1, le=100)
    track_forget_seconds: float = Field(default=3.0, gt=0, le=600)
    zones: list[ZoneConfig] = Field(default_factory=list)
    rules: list[RuleConfig] = Field(default_factory=list)
    clip: ClipConfig = Field(default_factory=ClipConfig)
    webhook: WebhookConfig = Field(default_factory=WebhookConfig)
    sound: SoundConfig = Field(default_factory=SoundConfig)
    telegram: TelegramConfig = Field(default_factory=TelegramConfig)
    server: ServerConfig = Field(default_factory=ServerConfig)
    storage: StorageConfig = Field(default_factory=StorageConfig)
    font_path: str = ""

    @field_validator("source", mode="before")
    @classmethod
    def _norm_source(cls, v: Any) -> Any:
        if v is None:
            raise ValueError("source boş ola bilməz")
        if isinstance(v, bool):
            raise ValueError("source rəqəm (kamera nömrəsi), URL, fayl yolu və ya 'mock' olmalıdır")
        if isinstance(v, str):
            s = v.strip()
            if not s:
                raise ValueError("source boş ola bilməz")
            if s.isdigit():
                return int(s)
            return s
        if isinstance(v, int):
            if v < 0:
                raise ValueError("kamera nömrəsi mənfi ola bilməz")
            return v
        raise ValueError("source rəqəm, URL, fayl yolu və ya 'mock' olmalıdır")

    @field_validator("classes_of_interest")
    @classmethod
    def _check_classes(cls, v: list[str]) -> list[str]:
        unknown = [c for c in v if c not in COCO_CLASSES]
        if unknown:
            raise ValueError(f"naməlum sinif(lər): {', '.join(unknown)}")
        # de-duplicate, keep order
        return list(dict.fromkeys(v))

    @model_validator(mode="after")
    def _cross_checks(self) -> "AppConfig":
        zone_names = [z.name for z in self.zones]
        dupes = {n for n in zone_names if zone_names.count(n) > 1}
        if dupes:
            raise ValueError(f"təkrarlanan zona adı: {', '.join(sorted(dupes))}")
        rule_names = [r.name for r in self.rules]
        dupes = {n for n in rule_names if rule_names.count(n) > 1}
        if dupes:
            raise ValueError(f"təkrarlanan qayda adı: {', '.join(sorted(dupes))}")
        for r in self.rules:
            if r.zone is not None and r.zone not in zone_names:
                raise ValueError(f"qayda '{r.name}': '{r.zone}' adlı zona yoxdur")
            bad = [c for c in r.classes if c not in self.classes_of_interest]
            if bad:
                raise ValueError(
                    f"qayda '{r.name}': {', '.join(bad)} maraqlı siniflər siyahısında (classes_of_interest) deyil"
                )
        return self

    # -- helpers -----------------------------------------------------------
    def display_name(self, cls_name: str) -> str:
        return self.class_names_az.get(cls_name, cls_name)

    def zone(self, name: str) -> ZoneConfig | None:
        return next((z for z in self.zones if z.name == name), None)

    def data_path(self) -> Path:
        p = Path(self.storage.data_dir)
        return p if p.is_absolute() else PROJECT_ROOT / p

    def host(self) -> str:
        return "0.0.0.0" if self.server.lan_access else "127.0.0.1"


def split_action_spec(spec: ActionSpec) -> tuple[str, dict[str, Any]]:
    """``"snapshot"`` -> ("snapshot", {}); ``{"webhook": {"url": ...}}`` -> ("webhook", {...})."""
    if isinstance(spec, str):
        return spec.strip(), {}
    if isinstance(spec, dict) and len(spec) == 1:
        name, params = next(iter(spec.items()))
        return str(name).strip(), dict(params or {})
    raise ValueError(f"əməliyyat yazılışı səhvdir: {spec!r}")


def _format_errors(exc: ValidationError) -> list[str]:
    out = []
    for e in exc.errors():
        loc = ".".join(str(p) for p in e.get("loc", ()))
        msg = e.get("msg", "")
        msg = msg.removeprefix("Value error, ")
        out.append(f"{loc}: {msg}" if loc else msg)
    return out


def validate_config(data: Any) -> AppConfig:
    """Validate a raw dict (e.g. parsed YAML). Raises ConfigError with readable messages."""
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise ConfigError(["konfiqurasiya YAML obyekti (açar: dəyər) olmalıdır"])
    try:
        return AppConfig.model_validate(data)
    except ValidationError as exc:
        raise ConfigError(_format_errors(exc)) from None


def parse_yaml(text: str) -> Any:
    try:
        return yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ConfigError([f"YAML səhvi: {exc}"]) from None


def parse_rules_yaml(text: str, base: AppConfig) -> list[RuleConfig]:
    """Validate a YAML list of rules against an existing config (zones, classes)."""
    data = parse_yaml(text)
    if data is None:
        data = []
    if isinstance(data, dict) and "rules" in data:
        data = data["rules"]
    if not isinstance(data, list):
        raise ConfigError(["qaydalar siyahı (- name: ...) şəklində olmalıdır"])
    raw = base.model_dump(mode="json")
    raw["rules"] = data
    return validate_config(raw).rules


def _num(v: float) -> float | int:
    return int(v) if float(v).is_integer() else v


def rules_to_yaml(rules: list[RuleConfig]) -> str:
    """Readable YAML for the settings textarea (no nulls, whole numbers without ``.0``)."""
    data = []
    for r in rules:
        d: dict[str, Any] = {"name": r.name, "classes": list(r.classes)}
        if r.zone is not None:
            d["zone"] = r.zone
        if r.time is not None:
            d["time"] = r.time
        d["min_seconds"] = _num(r.min_seconds)
        d["cooldown"] = _num(r.cooldown)
        d["actions"] = list(r.actions)
        if not r.enabled:
            d["enabled"] = False
        data.append(d)
    if not data:
        return "[]\n"
    return yaml.safe_dump(data, allow_unicode=True, sort_keys=False, default_flow_style=None)


def load_config(path: str | Path = DEFAULT_CONFIG_PATH) -> AppConfig:
    path = Path(path)
    if not path.exists():
        log.warning("Config file %s not found, using defaults", path)
        return AppConfig()
    text = path.read_text(encoding="utf-8")
    return validate_config(parse_yaml(text))


def dump_config(cfg: AppConfig) -> str:
    data = cfg.model_dump(mode="json")
    header = (
        "# Kamera Nəzarət Sistemi — konfiqurasiya\n"
        "# Bu fayl idarə panelindən yadda saxlanılıb. Şərhli nümunə: config.example.yaml\n\n"
    )
    return header + yaml.safe_dump(data, allow_unicode=True, sort_keys=False, default_flow_style=None)


def save_config(cfg: AppConfig, path: str | Path = DEFAULT_CONFIG_PATH) -> None:
    """Atomically write the config. The first save keeps a backup of the hand-written file."""
    path = Path(path)
    backup = path.with_suffix(path.suffix + ".bak")
    if path.exists() and not backup.exists():
        shutil.copy2(path, backup)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(dump_config(cfg), encoding="utf-8")
    tmp.replace(path)


class ConfigManager:
    """Holds the live config, persists changes and notifies listeners (the pipeline)."""

    def __init__(self, path: str | Path = DEFAULT_CONFIG_PATH, config: AppConfig | None = None):
        self.path = Path(path)
        self._lock = threading.RLock()
        self._config = config if config is not None else load_config(self.path)
        self._listeners: list[Callable[[AppConfig, AppConfig], None]] = []

    @property
    def config(self) -> AppConfig:
        with self._lock:
            return self._config

    def subscribe(self, fn: Callable[[AppConfig, AppConfig], None]) -> None:
        self._listeners.append(fn)

    def override(self, changes: dict[str, Any]) -> AppConfig:
        """Apply changes for this run only (not saved), e.g. ``--source`` on the command line."""
        with self._lock:
            raw = self._config.model_dump(mode="json")
            raw.update(changes)
            self._config = validate_config(raw)
            return self._config

    def update(self, changes: dict[str, Any]) -> AppConfig:
        """Merge top-level ``changes`` into the config, validate, save and notify."""
        with self._lock:
            old = self._config
            raw = old.model_dump(mode="json")
            raw.update(changes)
            new = validate_config(raw)
            save_config(new, self.path)
            self._config = new
        for fn in list(self._listeners):
            try:
                fn(old, new)
            except Exception:  # a listener must never break saving
                log.exception("config listener failed")
        return new
