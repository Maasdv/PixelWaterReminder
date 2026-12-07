"""Easing, sound processing, layout and the command line (no window needed)."""

import io
import json
import wave
from array import array
from datetime import datetime

import pytest

from pixel_water_reminder import app, paths, themes
from pixel_water_reminder.config import parse_settings
from pixel_water_reminder.easing import EASINGS
from pixel_water_reminder.layout import Layout, Point
from pixel_water_reminder.sound import load_wav, scale_volume
from pixel_water_reminder.winapi import Rect


@pytest.mark.parametrize("name", sorted(EASINGS))
def test_easings_start_at_0_and_end_at_1(name):
    ease = EASINGS[name]
    assert ease(0.0) == pytest.approx(0.0, abs=1e-9)
    assert ease(1.0) == pytest.approx(1.0, abs=1e-9)


def test_volume_scaling_16_bit():
    frames = array("h", [10000, -10000, 0]).tobytes()
    assert array("h", scale_volume(frames, 2, 50)).tolist() == [2500, -2500, 0]  # (50/100)^2
    assert scale_volume(frames, 2, 100) == frames


def test_volume_scaling_8_bit_is_centred_on_128():
    assert list(scale_volume(bytes([228, 28, 128]), 1, 50)) == [153, 103, 128]


def test_bundled_sound_loads_and_keeps_format():
    data = load_wav(paths.DEFAULT_SOUND, 70)
    with wave.open(io.BytesIO(data)) as out, wave.open(str(paths.DEFAULT_SOUND)) as src:
        assert out.getparams() == src.getparams()


AREA = Rect(0, 0, 1920, 1040)


def layout(position, slide_from="auto"):
    return Layout.compute(AREA, 60, 170, position, 40, slide_from)


def test_default_layout_matches_version_1_0_position():
    # 1.0: window (art + 4 blocks padding) placed 20 px from the work-area edge
    # -> the art itself ends 40 px from the edge, which is the new default margin.
    lay = layout("bottom-right")
    assert lay.rest == Point(1920 - 60 - 40, 1040 - 170 - 40)
    assert lay.hidden == Point(1920, lay.rest.y)  # starts just off the right edge


@pytest.mark.parametrize(
    ("position", "slide_from", "hidden"),
    [
        ("bottom-left", "auto", Point(-60, 830)),
        ("top-right", "top", Point(1820, -170)),
        ("top-left", "bottom", Point(40, 1040)),
        ("bottom-right", "none", Point(1820, 830)),
        ("center", "pop", Point(930, 435)),
        ("center", "auto", Point(930, 1040)),
    ],
)
def test_layout_corners_and_directions(position, slide_from, hidden):
    assert layout(position, slide_from).hidden == hidden


def test_scale_auto_follows_dpi_and_size(monkeypatch):
    monkeypatch.setattr(themes.winapi, "system_dpi", lambda: 144)  # 150 % scaling
    assert themes.resolve_scale("auto", "medium", 5) == 8
    assert themes.resolve_scale("auto", "huge", 5) == 15
    assert themes.resolve_scale(3, "huge", 5) == 3


def test_custom_sprite_errors_fall_back_to_bottle(tmp_path):
    settings, _ = parse_settings({"appearance": {"sprite": "missing.json"}})
    spec, _ = themes.build_spec(settings, tmp_path)
    assert spec.sprite.name == "Bottle"


def test_relative_paths_resolve_next_to_settings(tmp_path):
    (tmp_path / "sprites").mkdir()
    dot = {"name": "Dot", "legend": {"x": "#123456"}, "pixels": ["x"]}
    (tmp_path / "sprites" / "dot.json").write_text(json.dumps(dot))
    settings, _ = parse_settings({"appearance": {"sprite": "sprites/dot.json"}})
    assert themes.build_spec(settings, tmp_path)[0].sprite.name == "Dot"


def test_bottle_mode_spec_matches_version_1_0(monkeypatch):
    monkeypatch.setattr(themes.winapi, "system_dpi", lambda: 96)
    spec, _ = themes.build_spec(parse_settings({})[0], paths.ASSETS_DIR)
    assert (spec.scale, spec.position, spec.entrance, spec.in_ms, spec.message, spec.hop) == (
        5,
        "bottom-right",
        "auto",
        700,
        "",
        False,
    )
    assert themes.resolve_sound(parse_settings({})[0], paths.ASSETS_DIR) == paths.DEFAULT_SOUND


def test_gnome_mode_changes_the_whole_reminder(monkeypatch):
    monkeypatch.setattr(themes.winapi, "system_dpi", lambda: 96)
    settings, warnings = parse_settings({"mode": "gnome", "gnome": {"message": "Drink up!", "size": "large"}})
    assert warnings == []
    spec, _ = themes.build_spec(settings, paths.ASSETS_DIR)
    assert spec.sprite.name == "Gnome"
    assert (spec.position, spec.entrance, spec.message, spec.hop, spec.scale) == (
        "center",
        "pop",
        "Drink up!",
        True,
        12,
    )
    assert themes.resolve_sound(settings, paths.ASSETS_DIR) == paths.GNOME_SOUND


def test_gnome_sound_is_a_valid_wav():
    assert load_wav(paths.GNOME_SOUND, 50)[:4] == b"RIFF"


@pytest.fixture
def config(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    monkeypatch.setenv(paths.CONFIG_ENV_VAR, str(path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "data"))  # keep logs out of $HOME
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "data"))
    return path


def test_cli_check_config_ok_and_problems(config, capsys):
    assert app.main(["--check-config"]) == 0
    assert "Everything looks good" in capsys.readouterr().out
    config.write_text(json.dumps({"volume": "loud", "appearance": {"sprite": "nope.json"}}))
    assert app.main(["--check-config"]) == 1
    out = capsys.readouterr().out
    assert "volume" in out and "nope.json" in out


def test_cli_init_config(config, capsys):
    assert app.main(["--init-config", "--quiet"]) == 0
    assert json.loads(config.read_text())["interval_minutes"] == 60
    assert capsys.readouterr().out == ""


class MondayNoon(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 12, 7, 12, 0)


def test_disabled_and_scheduled_off_skip_the_popup(config, monkeypatch):
    shown = []
    monkeypatch.setattr(app, "_show_popup", lambda *args: shown.append(args))
    monkeypatch.setattr(app, "datetime", MondayNoon)

    config.write_text(json.dumps({"enabled": False}))
    assert app.main(["--remind"]) == 0 and shown == []

    config.write_text(json.dumps({"schedule": {"days": "weekends"}}))
    assert app.main(["--remind"]) == 0 and shown == []

    config.write_text(json.dumps({"schedule": {"days": "all"}}))
    assert app.main(["--remind"]) == 0 and len(shown) == 1
    shown.clear()

    assert app.main(["--test"]) == 0 and len(shown) == 1  # --test ignores both


def test_surprise_applies_to_reminders_and_test_but_not_preview(config, monkeypatch):
    calls = []
    monkeypatch.setattr(app, "_show_popup", lambda loaded, sprite, surprise=False: calls.append(surprise))
    monkeypatch.setattr(themes, "roll_surprise", lambda settings, roll=None: True)
    for args in (["--remind"], ["--test"], ["--preview"]):
        assert app.main(args) == 0
    assert calls == [True, True, False]


def test_no_arguments_opens_the_settings_window(config, monkeypatch):
    import sys
    import types

    opened = []
    fake = types.ModuleType("pixel_water_reminder.settings_ui")
    fake.run_settings_window = lambda path: opened.append(path) or 0
    monkeypatch.setitem(sys.modules, "pixel_water_reminder.settings_ui", fake)
    monkeypatch.setattr(app, "_show_popup", lambda *a: pytest.fail("no popup expected"))
    assert app.main([]) == 0
    assert opened == [config]


def test_surprise_gnome_is_a_hidden_20_percent():
    bottle, _ = parse_settings({})
    assert themes.SURPRISE_CHANCE == 20
    assert themes.roll_surprise(bottle, lambda: 0.19) is True
    assert themes.roll_surprise(bottle, lambda: 0.20) is False
    gnome, _ = parse_settings({"mode": "gnome"})
    assert themes.roll_surprise(gnome, lambda: 0.0) is False  # gnome mode is already a gnome


def test_surprise_rate_is_about_one_in_five():
    import random

    rng = random.Random(42)
    settings, _ = parse_settings({})
    gnomes = sum(themes.roll_surprise(settings, rng.random) for _ in range(10_000))
    assert 1800 < gnomes < 2200


def test_surprise_gnome_stays_45_seconds_and_ignores_clicks():
    settings, _ = parse_settings({"popup": {"auto_dismiss_seconds": 0}})
    spec, _ = themes.build_spec(settings, paths.ASSETS_DIR, surprise=True)
    assert spec.sprite.name == "Gnome"
    assert (spec.auto_dismiss_seconds, spec.clickable) == (45, False)


def test_gnome_mode_keeps_your_own_choices():
    settings, _ = parse_settings({"mode": "gnome", "popup": {"auto_dismiss_seconds": 30}})
    spec, _ = themes.build_spec(settings, paths.ASSETS_DIR)
    assert (spec.auto_dismiss_seconds, spec.clickable) == (30, True)


def test_each_character_has_its_own_sound(tmp_path):
    bottle, _ = parse_settings({})
    assert themes.resolve_sound(bottle, tmp_path) == paths.DEFAULT_SOUND
    assert themes.resolve_sound(bottle, tmp_path, gnome=True) == paths.GNOME_SOUND  # surprise gnome
    custom, _ = parse_settings({"sound_file": "beep.wav"})
    assert themes.resolve_sound(custom, tmp_path) == tmp_path / "beep.wav"
    assert themes.resolve_sound(custom, tmp_path, gnome=True) == paths.GNOME_SOUND
    gnome, _ = parse_settings({"mode": "gnome", "sound_file": "beep.wav"})
    assert themes.resolve_sound(gnome, tmp_path) == paths.GNOME_SOUND


def test_bottle_and_gnome_sounds_are_different_files():
    assert paths.DEFAULT_SOUND.read_bytes() != paths.GNOME_SOUND.read_bytes()


def test_old_surprise_setting_is_ignored_quietly():
    settings, warnings = parse_settings({"gnome": {"surprise_chance": 100}})
    assert warnings == [] and settings == parse_settings({})[0]


def test_gnome_sound_is_two_seconds():
    with wave.open(str(paths.GNOME_SOUND)) as w:
        assert w.getnframes() / w.getframerate() == pytest.approx(2.0, abs=0.01)


def test_surprise_sound_is_bass_boosted_and_repeats_for_45_seconds(config, monkeypatch):
    import array
    import math

    played = []
    monkeypatch.setattr(app.sound, "play", lambda path, volume, repeat_seconds=0: played.append((path, repeat_seconds)))

    class FakePopup:
        def __init__(self, spec):
            pass

        def run(self):
            pass

    import sys
    import types

    fake_popup = types.ModuleType("pixel_water_reminder.popup")  # no Tk needed
    fake_popup.Popup = FakePopup
    monkeypatch.setitem(sys.modules, "pixel_water_reminder.popup", fake_popup)
    monkeypatch.setattr(themes, "roll_surprise", lambda settings, roll=None: True)
    assert app.main(["--remind"]) == 0
    assert played == [(paths.SURPRISE_SOUND, 45)]

    def low_band(path):  # energy below ~250 Hz
        with wave.open(str(path)) as w:
            samples = array.array("h", w.readframes(w.getnframes()))
        alpha, y, energy = 1 - math.exp(-2 * math.pi * 250 / 44100), 0.0, 0.0
        for x in samples:
            y += alpha * (x - y)
            energy += y * y
        return energy

    assert low_band(paths.SURPRISE_SOUND) > 3 * low_band(paths.GNOME_SOUND)


def test_repeat_plays_until_the_deadline(monkeypatch):
    from pixel_water_reminder import sound as sound_module

    clock = [0.0]
    plays = []

    class FakeWinsound:
        SND_MEMORY = 4

        @staticmethod
        def PlaySound(data, flags):
            plays.append(clock[0])
            clock[0] += 2.0  # each play takes 2 seconds

    monkeypatch.setattr(sound_module, "winsound", FakeWinsound)
    monkeypatch.setattr(sound_module.time, "monotonic", lambda: clock[0])
    sound_module._play_memory(b"x", deadline=45)
    assert len(plays) == 23 and plays[-1] == 44.0  # keeps going for the full 45 seconds
