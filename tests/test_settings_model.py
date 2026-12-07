from pixel_water_reminder.config import Settings, parse_settings
from pixel_water_reminder.settings_model import (
    AUTO_HIDE_LABELS,
    POSITION_LABELS,
    Form,
    apply_form,
    form_from_settings,
    validate_form,
)


def test_defaults_round_trip_through_the_form():
    form = form_from_settings(Settings())
    assert form == Form()
    settings, warnings = parse_settings(apply_form({}, form))
    assert warnings == [] and settings == Settings()


def test_switching_to_gnome_mode():
    form = Form(mode="gnome", gnome_message="Hydrate!", gnome_size="huge", gnome_hop=False)
    settings, warnings = parse_settings(apply_form({}, form))
    assert warnings == []
    assert settings.mode == "gnome"
    assert (settings.gnome.message, settings.gnome.size, settings.gnome.hop) == ("Hydrate!", "huge", False)


def test_hand_edited_and_advanced_keys_are_preserved():
    raw = {
        "_note": "mine",
        "animation": {"easing_in": "bounce_out"},
        "appearance": {"palette": {"cap": "#00ff00"}, "sprite": "x.json"},
        "popup": {"margin": 12},
    }
    data = apply_form(raw, Form(volume=20))
    assert data["_note"] == "mine"
    assert data["animation"] == {"easing_in": "bounce_out"}
    assert data["appearance"]["palette"] == {"cap": "#00ff00"} and data["appearance"]["sprite"] == "x.json"
    assert data["popup"]["margin"] == 12 and data["volume"] == 20
    assert raw["popup"] == {"margin": 12}  # input not modified


def test_quiet_hours_on_and_off():
    on = apply_form({}, Form(quiet_enabled=True, quiet_start="21:30", quiet_end="07:00"))
    assert on["schedule"]["quiet_hours"] == {"start": "21:30", "end": "07:00"}
    off = apply_form(on, Form(quiet_enabled=False))
    assert off["schedule"]["quiet_hours"] is None
    form = form_from_settings(parse_settings(on)[0])
    assert (form.quiet_enabled, form.quiet_start, form.quiet_end) == (True, "21:30", "07:00")


def test_validation_messages_are_friendly():
    problems = validate_form(Form(interval_minutes=0, quiet_enabled=True, quiet_start="25:00", days=set()))
    text = " ".join(problems)
    assert "between 1 and 1440" in text
    assert "'25:00' is not a time" in text
    assert "at least one day" in text
    assert validate_form(Form()) == []


def test_every_choice_shown_in_the_window_is_a_valid_setting():
    for position in POSITION_LABELS:
        for seconds in AUTO_HIDE_LABELS:
            assert validate_form(Form(position=position, auto_dismiss_seconds=seconds)) == []


def test_saving_removes_the_retired_surprise_option():
    data = apply_form({"gnome": {"surprise_chance": 100, "message": "hi"}}, Form())
    assert "surprise_chance" not in data["gnome"]


def test_hide_options_are_five_choices_from_3_seconds_to_90():
    assert list(AUTO_HIDE_LABELS) == [3, 10, 30, 60, 90]
    assert Form().auto_dismiss_seconds == 10


def test_old_wait_for_click_setting_shows_as_the_default():
    settings, _ = parse_settings({"popup": {"auto_dismiss_seconds": 0}})
    assert form_from_settings(settings).auto_dismiss_seconds == 10
