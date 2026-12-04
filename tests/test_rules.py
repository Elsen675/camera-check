import datetime as dt

import pytest

from app.config import RuleConfig
from app.rules import RuleEngine, TrackedObject, in_time_window, parse_time_window

NOON = dt.datetime(2026, 1, 1, 12, 0)
NIGHT = dt.datetime(2026, 1, 1, 23, 30)


def obj(tid=1, cls="person", zones=("darvaza",)):
    return TrackedObject(track_id=tid, cls_name=cls, label=cls, confidence=0.9, box=(0, 0, 10, 10), zones=list(zones))


@pytest.mark.parametrize("now,window,expected", [
    ("12:00", "08:00-18:00", True), ("08:00", "08:00-18:00", True), ("18:00", "08:00-18:00", False),
    ("07:59", "08:00-18:00", False),
    ("23:00", "22:00-06:00", True), ("02:00", "22:00-06:00", True), ("05:59", "22:00-06:00", True),
    ("06:00", "22:00-06:00", False), ("12:00", "22:00-06:00", False), ("22:00", "22:00-06:00", True),
    ("12:00", None, True), ("03:00", "00:00-00:00", True),
])
def test_time_window(now, window, expected):
    h, m = map(int, now.split(":"))
    assert in_time_window(dt.time(h, m), window) is expected


def test_parse_time_window():
    assert parse_time_window("22:00-06:30") == (dt.time(22, 0), dt.time(6, 30))


def test_class_and_zone_filter():
    eng = RuleEngine([RuleConfig(name="r", classes=["person"], zone="darvaza", cooldown=0)])
    assert len(eng.evaluate([obj(1, "car")], 0, NOON)) == 0
    assert len(eng.evaluate([obj(2, zones=())], 0, NOON)) == 0
    m = eng.evaluate([obj(3)], 0, NOON)
    assert len(m) == 1 and m[0].obj.track_id == 3 and m[0].zone == "darvaza"


def test_empty_classes_matches_any():
    eng = RuleEngine([RuleConfig(name="r", cooldown=0)])
    assert len(eng.evaluate([obj(1, "dog", ())], 0, NOON)) == 1


def test_time_rule_only_fires_at_night():
    eng = RuleEngine([RuleConfig(name="gecə", time="22:00-06:00", cooldown=0)])
    assert eng.evaluate([obj(1)], 0, NOON) == []
    assert len(eng.evaluate([obj(1)], 1, NIGHT)) == 1


def test_min_seconds_requires_persistence():
    eng = RuleEngine([RuleConfig(name="r", min_seconds=2, cooldown=0)])
    assert eng.evaluate([obj()], 100.0, NOON) == []
    assert eng.evaluate([obj()], 101.0, NOON) == []
    assert len(eng.evaluate([obj()], 102.0, NOON)) == 1
    # fires only once per track while the condition keeps holding
    assert eng.evaluate([obj()], 103.0, NOON) == []


def test_min_seconds_resets_when_condition_breaks():
    eng = RuleEngine([RuleConfig(name="r", zone="darvaza", min_seconds=2, cooldown=0)])
    eng.evaluate([obj()], 100.0, NOON)
    eng.evaluate([obj(zones=())], 101.5, NOON)  # stepped out of the zone
    assert eng.evaluate([obj()], 102.0, NOON) == []  # timer restarted at 102
    assert eng.evaluate([obj()], 103.9, NOON) == []
    assert len(eng.evaluate([obj()], 104.0, NOON)) == 1


def test_missing_frames_do_not_reset_timer():
    eng = RuleEngine([RuleConfig(name="r", min_seconds=2, cooldown=0)])
    eng.evaluate([obj()], 100.0, NOON)
    eng.evaluate([], 101.0, NOON)  # detector missed the object for a frame
    assert len(eng.evaluate([obj()], 102.0, NOON)) == 1


def test_cooldown_blocks_other_tracks():
    eng = RuleEngine([RuleConfig(name="r", cooldown=60)])
    assert len(eng.evaluate([obj(1)], 0.0, NOON)) == 1
    assert eng.evaluate([obj(1), obj(2)], 30.0, NOON) == []
    m = eng.evaluate([obj(1), obj(2)], 60.0, NOON)
    assert [x.obj.track_id for x in m] == [2]


def test_cooldown_applies_after_reentry():
    eng = RuleEngine([RuleConfig(name="r", zone="darvaza", cooldown=10)])
    assert len(eng.evaluate([obj()], 0.0, NOON)) == 1
    eng.evaluate([obj(zones=())], 1.0, NOON)
    assert eng.evaluate([obj()], 5.0, NOON) == []  # back in the zone, but cooling down
    assert len(eng.evaluate([obj()], 10.0, NOON)) == 1


def test_disabled_rule_and_forget_track():
    eng = RuleEngine([RuleConfig(name="off", enabled=False), RuleConfig(name="on", cooldown=0)])
    assert [m.rule.name for m in eng.evaluate([obj()], 0, NOON)] == ["on"]
    eng.forget_track(1)
    assert [m.rule.name for m in eng.evaluate([obj()], 1, NOON)] == ["on"]


def test_set_rules_keeps_state_of_unchanged_rules():
    r1 = RuleConfig(name="a", cooldown=100)
    eng = RuleEngine([r1])
    assert eng.evaluate([obj()], 0, NOON)
    eng.set_rules([r1, RuleConfig(name="b", cooldown=100)])
    names = [m.rule.name for m in eng.evaluate([obj(2)], 1, NOON)]
    assert names == ["b"]  # "a" still cooling down
