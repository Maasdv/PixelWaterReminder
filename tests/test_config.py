import json
import re
from datetime import datetime, time
from pathlib import Path

import pytest

from pixel_water_reminder.config import (
    QuietHours,
    Settings,
    init_config_file,
    load_settings,
    parse_settings,
    to_dict,
)

EXAMPLE = Path(__file__).parent.parent / "examples" / "settings.example.json"


def test_defaults_match_version_1_0():
    s = Settings()
    assert (s.enabled, s.sound, s.volume, s.interval_minutes) == (True, True, 70, 60)
    assert s.popup.position == "bottom-right"
    assert (s.animation.slide_in_ms, s.animation.slide_out_ms) == (700, 450)
    assert s.schedule.is_active(datetime(2026, 12, 7, 3, 0))  # always on by default


def test_version_1_0_file_still_parses():
    settings, warnings = parse_settings({"enabled": False, "sound": True, "volume": 30, "interval_minutes": 15})
    assert warnings == []
    assert (settings.enabled, settings.volume, settings.interval_minutes) == (False, 30, 15)


def test_invalid_values_fall_back_to_defaults_with_warnings():
    settings, warnings = parse_settings({"enabled": "yes", "interval_minutes": 0, "popup": {"position": "middle"}})
    assert settings.enabled is True
    assert settings.interval_minutes == 60
    assert settings.popup.position == "bottom-right"
    assert len(warnings) == 3
    assert "using default 60" in warnings[1]


def test_volume_is_clamped_like_1_0():
    assert parse_settings({"volume": 150})[0].volume == 100
    assert parse_settings({"volume": -5})[0].volume == 0
    assert parse_settings({"volume": 33.6})[0].volume == 34


def test_booleans_are_not_numbers():
    settings, warnings = parse_settings({"volume": True})
    assert settings.volume == 70 and warnings


def test_unknown_keys_suggest_the_right_name():
    _, warnings = parse_settings({"intervall_minutes": 5, "popup": {"postion": "top-left"}})
    assert "did you mean 'interval_minutes'" in warnings[0]
    assert warnings[1].startswith("popup.postion") and "'position'" in warnings[1]


def test_comment_keys_are_ignored():
    assert parse_settings({"_note": "hi", "$schema": "x", "popup": {"_why": "because"}})[1] == []


def test_section_must_be_an_object():
    settings, warnings = parse_settings({"popup": "bottom-left"})
    assert settings.popup.position == "bottom-right" and "expected an object" in warnings[0]


def test_palette_colors_are_normalised():
    settings, _ = parse_settings({"appearance": {"palette": {"cap": "#F00"}}})
    assert settings.appearance.palette == {"cap": "#ff0000"}
    _, warnings = parse_settings({"appearance": {"palette": {"cap": "red"}}})
    assert "not a color" in warnings[0]


@pytest.mark.parametrize(
    ("start", "end", "moment", "inside"),
    [
        ("22:00", "07:00", "23:30", True),
        ("22:00", "07:00", "06:59", True),
        ("22:00", "07:00", "07:00", False),
        ("12:00", "13:00", "12:30", True),
        ("12:00", "13:00", "13:30", False),
    ],
)
def test_quiet_hours_wrap_past_midnight(start, end, moment, inside):
    settings, warnings = parse_settings({"schedule": {"quiet_hours": {"start": start, "end": end}}})
    assert warnings == []
    hh, mm = map(int, moment.split(":"))
    assert settings.schedule.quiet_hours.contains(time(hh, mm)) is inside


def test_days_aliases_and_lists():
    weekdays, _ = parse_settings({"schedule": {"days": "weekdays"}})
    assert not weekdays.schedule.is_active(datetime(2026, 12, 6, 12))  # Sunday
    assert weekdays.schedule.is_active(datetime(2026, 12, 7, 12))  # Monday
    listed, _ = parse_settings({"schedule": {"days": ["Saturday", "sun"]}})
    assert listed.schedule.days == ("sat", "sun")


def test_round_trip_of_defaults():
    data = to_dict(Settings())
    settings, warnings = parse_settings(json.loads(json.dumps(data)))
    assert warnings == [] and settings == Settings()


def test_quiet_hours_round_trip():
    settings, _ = parse_settings({"schedule": {"quiet_hours": {"start": "7:05", "end": "08:00"}}})
    assert settings.schedule.quiet_hours == QuietHours(time(7, 5), time(8, 0))
    assert to_dict(settings)["schedule"]["quiet_hours"] == {"start": "07:05", "end": "08:00"}


def test_example_settings_file_is_valid():
    loaded = load_settings(EXAMPLE)
    assert loaded.warnings == []
    assert loaded.settings.popup.position == "bottom-left"


def test_missing_file_means_defaults(tmp_path):
    loaded = load_settings(tmp_path / "nope.json")
    assert not loaded.exists and loaded.settings == Settings() and loaded.warnings == []


def test_broken_json_reports_location(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text('{\n  "volume": 50,\n}', encoding="utf-8")
    loaded = load_settings(path)
    assert loaded.settings == Settings()
    assert re.search(r"line \d+ column \d+", loaded.warnings[0])


def test_utf8_bom_from_powershell_is_accepted(tmp_path):
    path = tmp_path / "settings.json"
    path.write_bytes(b"\xef\xbb\xbf" + b'{"volume": 10}')
    assert load_settings(path).settings.volume == 10


def test_init_config_creates_then_only_adds_missing_keys(tmp_path):
    path = tmp_path / "sub" / "settings.json"
    assert "Created" in init_config_file(path)
    assert json.loads(path.read_text())["popup"]["margin"] == 40

    path.write_text(json.dumps({"volume": 5, "popup": {"margin": 3}, "_mine": True}))
    assert "Added" in init_config_file(path)
    data = json.loads(path.read_text())
    assert data["volume"] == 5 and data["popup"]["margin"] == 3 and data["_mine"] is True
    assert data["popup"]["position"] == "bottom-right" and "schedule" in data
    assert "already" in init_config_file(path)


def test_init_config_never_overwrites_a_broken_file(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text("{oops", encoding="utf-8")
    assert "untouched" in init_config_file(path)
    assert path.read_text() == "{oops"
