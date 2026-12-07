"""Disco mode: choreography maths, settings and wiring (no window needed)."""

import array
import json
import math
import sys
import types
import wave

import pytest

from pixel_water_reminder import app, dance, paths, themes
from pixel_water_reminder.config import parse_settings
from pixel_water_reminder.settings_model import MODE_INFO, Form, apply_form, form_from_settings
from pixel_water_reminder.sprite import Sprite

CHOREO = dance.Choreography(list(dance.MOVES))


@pytest.mark.parametrize("name", sorted(dance.MOVES))
def test_every_move_stays_on_the_dance_floor(name):
    for i in range(400):
        t = i * 0.05
        for k in (0, 1):
            u, v = dance.MOVES[name](t, k)
            assert -0.001 <= u <= 1.001 and -0.001 <= v <= 1.001, (name, t, k, u, v)


def test_dancers_never_teleport_between_moves():
    step = 1 / 30
    for k in (0, 1):
        previous = CHOREO.position(0, k)
        for i in range(1, int(60 / step)):
            current = CHOREO.position(i * step, k)
            assert math.dist(previous, current) < 0.06, (i * step, k)
            previous = current


def test_moves_change_every_eight_beats():
    period = dance.MOVE_BEATS * dance.BEAT
    seen = [CHOREO.move_at(period * n + 0.1) for n in range(len(dance.MOVES))]
    assert seen == list(range(len(dance.MOVES)))


def test_bottle_spins_and_gnome_hops_and_turns():
    beat = dance.BEAT
    bottle = [CHOREO.pose(i * beat / 4, 0, "bottle").scale_x for i in range(8)]
    assert min(bottle) < -0.9 and max(bottle) > 0.9  # flips all the way round
    gnome = [CHOREO.pose(i * beat / 4, 1, "gnome") for i in range(16)]
    assert {p.scale_x > 0 for p in gnome} == {True, False}  # faces both ways
    assert max(p.lift for p in gnome) > 0.9 and min(p.lift for p in gnome) < 0.1  # hops on the beat


def test_unknown_move_is_rejected():
    with pytest.raises(ValueError):
        dance.Choreography(["moonwalk"])


def test_disco_mode_setting_and_window_form():
    settings, warnings = parse_settings({"mode": "disco", "disco": {"lights": False}})
    assert warnings == [] and settings.mode == "disco" and settings.disco.lights is False
    assert "disco" in MODE_INFO
    form = form_from_settings(settings)
    assert (form.mode, form.disco_lights) == ("disco", False)
    assert apply_form({}, Form(mode="disco", disco_lights=True))["disco"] == {"lights": True}


def test_disco_sound_is_a_two_second_beat_loop():
    with wave.open(str(paths.DISCO_SOUND)) as w:
        assert w.getnframes() / w.getframerate() == pytest.approx(2.0, abs=0.01)
        samples = array.array("h", w.readframes(w.getnframes()))
    assert abs(samples[-1] - samples[0]) < 500  # loops without a click
    quarter = len(samples) // 8  # loud on each beat, quieter in between
    loud = [max(map(abs, samples[i * 2 * quarter : i * 2 * quarter + quarter // 2])) for i in range(4)]
    assert min(loud) > 10_000
    assert themes.resolve_sound(parse_settings({"mode": "disco"})[0], paths.ASSETS_DIR) == paths.DISCO_SOUND


def test_disco_ball_sprite_loads():
    ball, warnings = Sprite.load(paths.DISCO_BALL_SPRITE)
    assert warnings == [] and ball.name == "Disco ball"


@pytest.fixture
def config(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    monkeypatch.setenv(paths.CONFIG_ENV_VAR, str(path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "data"))
    return path


def test_disco_reminder_starts_the_party_with_the_looping_mix(config, monkeypatch):
    parties, played = [], []

    class FakeParty:
        def __init__(self, **kwargs):
            parties.append(kwargs)

        def run(self):
            pass

    fake = types.ModuleType("pixel_water_reminder.disco")
    fake.DiscoParty = FakeParty
    monkeypatch.setitem(sys.modules, "pixel_water_reminder.disco", fake)
    monkeypatch.setattr(app.sound, "play", lambda path, volume, repeat_seconds=0: played.append((path, repeat_seconds)))
    monkeypatch.setattr(themes, "roll_surprise", lambda settings, roll=None: False)
    config.write_text(json.dumps({"mode": "disco", "popup": {"auto_dismiss_seconds": 30}}))

    assert app.main(["--remind"]) == 0
    assert parties[0]["seconds"] == 30 and parties[0]["lights"] is True
    assert played == [(paths.DISCO_SOUND, 30)]


def test_surprise_gnome_never_interrupts_disco():
    assert themes.roll_surprise(parse_settings({"mode": "disco"})[0], lambda: 0.0) is False
