"""Rule matching: classes, zone, time window, min_seconds persistence and cooldown."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from typing import Iterable

from .config import RuleConfig


@dataclass
class TrackedObject:
    """One tracked object in the current frame (pixel box in the processed frame)."""

    track_id: int
    cls_name: str
    label: str
    confidence: float
    box: tuple[float, float, float, float]
    zones: list[str] = field(default_factory=list)


@dataclass
class RuleMatch:
    rule: RuleConfig
    obj: TrackedObject
    zone: str | None


def parse_time_window(window: str) -> tuple[dt.time, dt.time]:
    start_s, end_s = (part.strip() for part in window.split("-", 1))
    sh, sm = (int(p) for p in start_s.split(":"))
    eh, em = (int(p) for p in end_s.split(":"))
    return dt.time(sh, sm), dt.time(eh, em)


def in_time_window(now: dt.time, window: str | None) -> bool:
    """True if ``now`` is inside ``"HH:MM-HH:MM"``. Windows may wrap midnight
    (``22:00-06:00``); the start is inclusive, the end exclusive; equal start and
    end mean the whole day. ``None`` means always."""
    if not window:
        return True
    start, end = parse_time_window(window)
    if start == end:
        return True
    if start < end:
        return start <= now < end
    return now >= start or now < end


class RuleEngine:
    """Stateful evaluator. Call :meth:`evaluate` once per processed frame.

    * ``min_seconds`` – the rule's condition must hold continuously for this long
      for the same track before it fires.
    * ``cooldown`` – after a rule fires it will not fire again (for any object)
      until this many seconds have passed.
    * A given track fires a given rule at most once while it keeps satisfying
      the condition; if it leaves the condition (e.g. walks out of the zone) and
      comes back it can fire again (subject to cooldown).
    """

    def __init__(self, rules: Iterable[RuleConfig] = ()):
        self._rules: list[RuleConfig] = []
        self._since: dict[tuple[str, int], float] = {}
        self._fired: set[tuple[str, int]] = set()
        self._last_fire: dict[str, float] = {}
        self.set_rules(rules)

    @property
    def rules(self) -> list[RuleConfig]:
        return list(self._rules)

    def set_rules(self, rules: Iterable[RuleConfig]) -> None:
        new_rules = list(rules)
        old = {r.name: r for r in self._rules}
        keep = {r.name for r in new_rules if old.get(r.name) == r}
        # drop state of rules that were removed or changed
        self._since = {k: v for k, v in self._since.items() if k[0] in keep}
        self._fired = {k for k in self._fired if k[0] in keep}
        self._last_fire = {k: v for k, v in self._last_fire.items() if k in keep}
        self._rules = new_rules

    def forget_track(self, track_id: int) -> None:
        self._since = {k: v for k, v in self._since.items() if k[1] != track_id}
        self._fired = {k for k in self._fired if k[1] != track_id}

    @staticmethod
    def condition(rule: RuleConfig, obj: TrackedObject, now: dt.datetime) -> bool:
        if rule.classes and obj.cls_name not in rule.classes:
            return False
        if rule.zone is not None and rule.zone not in obj.zones:
            return False
        return in_time_window(now.time(), rule.time)

    def evaluate(self, objects: Iterable[TrackedObject], now_ts: float, now: dt.datetime | None = None) -> list[RuleMatch]:
        now = now or dt.datetime.fromtimestamp(now_ts)
        objects = list(objects)
        matches: list[RuleMatch] = []
        for rule in self._rules:
            if not rule.enabled:
                continue
            for obj in objects:
                key = (rule.name, obj.track_id)
                if not self.condition(rule, obj, now):
                    self._since.pop(key, None)
                    self._fired.discard(key)
                    continue
                since = self._since.setdefault(key, now_ts)
                if key in self._fired:
                    continue
                if now_ts - since < rule.min_seconds:
                    continue
                last = self._last_fire.get(rule.name)
                if last is not None and now_ts - last < rule.cooldown:
                    continue
                self._last_fire[rule.name] = now_ts
                self._fired.add(key)
                matches.append(RuleMatch(rule=rule, obj=obj, zone=rule.zone))
        return matches
