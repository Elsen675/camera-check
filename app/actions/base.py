"""Action plugin base class, registry and dispatcher.

To add a new action: create a module in ``app/actions/`` with a subclass of
:class:`Action` decorated with ``@register``, import it in
``app/actions/__init__.py`` and add its name to ``KNOWN_ACTIONS`` in
``app/config.py``. Rules can then list it under ``actions:``.
"""

from __future__ import annotations

import datetime as dt
import logging
import re
import unicodedata
from concurrent.futures import Executor, Future
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, ClassVar

import numpy as np

from ..config import AppConfig, ActionSpec, split_action_spec

if TYPE_CHECKING:  # pragma: no cover
    from ..clips import ClipManager
    from ..storage import Storage

log = logging.getLogger(__name__)

REGISTRY: dict[str, type["Action"]] = {}
MEDIA_COLUMNS = ("snapshot", "clip")


def register(cls: type["Action"]) -> type["Action"]:
    if not cls.name:
        raise ValueError(f"{cls.__name__} has no name")
    REGISTRY[cls.name] = cls
    return cls


@dataclass
class ActionEvent:
    """Everything an action needs to know about a fired rule."""

    event_id: int
    ts: float
    rule: str
    cls_name: str
    label: str
    confidence: float
    track_id: int | None
    zone: str | None
    frame: np.ndarray  # annotated BGR frame at the moment the rule fired
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def time_str(self) -> str:
        return dt.datetime.fromtimestamp(self.ts).strftime("%Y-%m-%d %H:%M:%S")

    def caption(self) -> str:
        parts = [f"⚠️ {self.rule}", f"{self.label} ({self.confidence:.0%})"]
        if self.zone:
            parts.append(f"zona: {self.zone}")
        parts.append(self.time_str)
        return "\n".join(parts)

    def to_json(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id, "time": self.time_str, "timestamp": self.ts, "rule": self.rule,
            "class": self.cls_name, "label": self.label, "confidence": round(self.confidence, 3),
            "track_id": self.track_id, "zone": self.zone, **self.extra,
        }


@dataclass
class ActionContext:
    storage: "Storage"
    get_config: Callable[[], AppConfig]
    clip_manager: "ClipManager | None" = None
    env: dict[str, str] | None = None  # defaults to os.environ

    def getenv(self, key: str) -> str:
        import os

        src = self.env if self.env is not None else os.environ
        return (src.get(key) or "").strip()

    @property
    def data_dir(self) -> Path:
        return self.storage.data_dir


def slugify(text: str, max_len: int = 40) -> str:
    text = text.translate(str.maketrans({"ə": "e", "Ə": "E", "ı": "i", "İ": "I"}))
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-").lower()
    return (text or "event")[:max_len]


def media_filename(event: ActionEvent, ext: str) -> str:
    stamp = dt.datetime.fromtimestamp(event.ts).strftime("%Y%m%d_%H%M%S")
    return f"{stamp}_{slugify(event.rule)}_{event.event_id}.{ext}"


class Action:
    """Base class. ``run`` executes in a worker thread and may return a dict with
    status info; its ``snapshot``/``clip`` keys (paths relative to the data dir)
    are stored on the event row."""

    name: ClassVar[str] = ""

    def __init__(self, ctx: ActionContext):
        self.ctx = ctx

    def run(self, event: ActionEvent, params: dict[str, Any]) -> dict[str, Any] | None:  # pragma: no cover
        raise NotImplementedError


class ActionRunner:
    """Runs a rule's actions in a thread pool so slow ones (Telegram, webhook)
    never stall video processing."""

    def __init__(self, ctx: ActionContext, executor: Executor | None = None):
        self.ctx = ctx
        self.executor = executor
        self._instances: dict[str, Action] = {}

    def get(self, name: str) -> Action:
        if name not in self._instances:
            if name not in REGISTRY:
                raise KeyError(f"unknown action {name!r}")
            self._instances[name] = REGISTRY[name](self.ctx)
        return self._instances[name]

    def run_one(self, name: str, params: dict[str, Any], event: ActionEvent) -> dict[str, Any] | None:
        try:
            result = self.get(name).run(event, params)
            media = {k: v for k, v in (result or {}).items() if k in MEDIA_COLUMNS}
            if media:
                self.ctx.storage.update_event(event.event_id, **media)
            return result
        except Exception:
            log.exception("Action %s failed for event %s", name, event.event_id)
            return None

    def dispatch(self, event: ActionEvent, specs: list[ActionSpec]) -> list[Future | dict | None]:
        out = []
        for spec in specs:
            name, params = split_action_spec(spec)
            if self.executor is None:
                out.append(self.run_one(name, params, event))
            else:
                out.append(self.executor.submit(self.run_one, name, params, event))
        return out
