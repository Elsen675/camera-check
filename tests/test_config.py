import pytest
import yaml

from app.config import (AppConfig, ConfigError, ConfigManager, load_config, parse_rules_yaml, rules_to_yaml,
                        validate_config)
from tests.conftest import ROOT


def test_repo_config_files_are_valid():
    for name in ("config.yaml", "config.example.yaml"):
        cfg = load_config(ROOT / name)
        assert cfg.source == 0
        assert cfg.display_name("person") == "insan"


def test_defaults():
    cfg = validate_config({})
    assert cfg.source == 0 and cfg.confidence == 0.5 and cfg.fps_limit == 10 and cfg.frame_width == 960
    assert cfg.model == "yolo11n.pt"
    assert set(cfg.classes_of_interest) == {"person", "car", "truck", "bus", "motorcycle", "bicycle", "dog", "cat", "bird"}
    assert cfg.display_name("truck") == "yük maşını"
    assert cfg.display_name("chair") == "chair"  # English fallback
    assert cfg.host() == "127.0.0.1"


@pytest.mark.parametrize("value,expected", [
    (0, 0), ("1", 1), ("mock", "mock"), ("rtsp://u:p@192.168.1.10:554/s1", "rtsp://u:p@192.168.1.10:554/s1"),
    ("video.mp4", "video.mp4"), (" 2 ", 2),
])
def test_source_values(value, expected):
    assert validate_config({"source": value}).source == expected


@pytest.mark.parametrize("data,fragment", [
    ({"source": ""}, "source"),
    ({"source": -1}, "mənfi"),
    ({"confidence": 1.5}, "confidence"),
    ({"fps_limit": 0}, "fps_limit"),
    ({"classes_of_interest": ["person", "dragon"]}, "dragon"),
    ({"zones": [{"name": "a", "points": [[0, 0], [1, 1]]}]}, "3 nöqtə"),
    ({"zones": [{"name": "a", "points": [[0, 0], [2, 1], [0, 1]]}]}, "0–1"),
    ({"zones": [{"name": "a", "points": [[0, 0], [1, 0], [0, 1]]}] * 2}, "təkrarlanan zona"),
    ({"rules": [{"name": "r", "zone": "nope"}]}, "zona yoxdur"),
    ({"rules": [{"name": "r", "time": "25:00-06:00"}]}, "SS:DD"),
    ({"rules": [{"name": "r", "actions": ["fireworks"]}]}, "naməlum əməliyyat"),
    ({"rules": [{"name": "r", "classes": ["chair"]}]}, "classes_of_interest"),
    ({"rules": [{"name": "r"}, {"name": "r"}]}, "təkrarlanan qayda"),
    ({"unknown_key": 1}, "unknown_key"),
])
def test_invalid_configs(data, fragment):
    with pytest.raises(ConfigError) as exc:
        validate_config(data)
    assert fragment in str(exc.value)


def test_rule_with_spec_example():
    cfg = validate_config({
        "zones": [{"name": "darvaza", "points": [[0, 0], [1, 0], [1, 1]]}],
        "rules": [{"name": "gecə insan darvazada", "classes": ["person"], "zone": "darvaza", "time": "22:00-06:00",
                   "min_seconds": 2, "cooldown": 60, "actions": ["snapshot", "clip", "telegram", "sound",
                                                                {"webhook": {"url": "http://x"}}]}],
    })
    assert cfg.rules[0].zone == "darvaza"


def test_parse_rules_yaml_round_trip():
    base = AppConfig()
    text = "- name: a\n  classes: [person]\n  actions: [snapshot]\n- name: b\n  time: '22:00-06:00'\n"
    rules = parse_rules_yaml(text, base)
    assert [r.name for r in rules] == ["a", "b"]
    again = parse_rules_yaml(rules_to_yaml(rules), base)
    assert again == rules
    assert parse_rules_yaml("", base) == []


def test_parse_rules_yaml_errors():
    with pytest.raises(ConfigError, match="YAML"):
        parse_rules_yaml("- name: [unclosed", AppConfig())
    with pytest.raises(ConfigError, match="siyahı"):
        parse_rules_yaml("name: x", AppConfig())


def test_manager_update_saves_and_notifies(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("# hand written\nsource: 0\n", encoding="utf-8")
    cm = ConfigManager(path)
    seen = []
    cm.subscribe(lambda old, new: seen.append((old.source, new.source)))
    cm.update({"source": "rtsp://cam/stream"})
    assert seen == [(0, "rtsp://cam/stream")]
    assert yaml.safe_load(path.read_text(encoding="utf-8"))["source"] == "rtsp://cam/stream"
    assert (tmp_path / "config.yaml.bak").read_text(encoding="utf-8").startswith("# hand written")
    assert load_config(path).source == "rtsp://cam/stream"


def test_manager_rejects_invalid_update(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("source: 0\n", encoding="utf-8")
    cm = ConfigManager(path)
    with pytest.raises(ConfigError):
        cm.update({"confidence": 7})
    assert cm.config.confidence == 0.5
    assert path.read_text(encoding="utf-8") == "source: 0\n"


def test_override_does_not_save(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("source: 0\n", encoding="utf-8")
    cm = ConfigManager(path)
    cm.override({"source": "mock"})
    assert cm.config.source == "mock"
    assert path.read_text(encoding="utf-8") == "source: 0\n"


def test_missing_file_gives_defaults(tmp_path):
    assert load_config(tmp_path / "missing.yaml") == AppConfig()
