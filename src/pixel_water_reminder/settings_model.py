"""What the settings window edits, kept free of any UI code so it is testable.

``Form`` holds the values shown in the window. ``form_from_settings`` fills it
from the current settings; ``apply_form`` writes it back into the raw
settings.json data, changing only the keys the window manages. Anything else a
user added by hand (advanced options, ``_notes``) is preserved.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any

from .config import DAY_NAMES, RETIRED_KEYS, ConfigError, Settings, parse_clock, parse_settings

MODE_INFO = {
    "bottle": ("Water bottle", "A little bottle slides in at the corner of your screen."),
    "gnome": ("Gnome mode", "A gnome pops up in the middle of your screen and tells you to drink."),
    "disco": ("Disco mode", "The gnome and the bottle dance across your screen and turn it into a disco."),
}
POSITION_LABELS = {
    "bottom-right": "Bottom right",
    "bottom-left": "Bottom left",
    "top-right": "Top right",
    "top-left": "Top left",
    "center": "Middle of the screen",
}
SIZE_LABELS = {"small": "Small", "medium": "Medium", "large": "Large", "huge": "Huge"}
AUTO_HIDE_LABELS = {
    3: "After 3 seconds",
    10: "After 10 seconds",
    30: "After 30 seconds",
    60: "After 1 minute",
    90: "After 1.5 minutes",
}
DEFAULT_AUTO_HIDE = 10
DAY_LABELS = dict(zip(DAY_NAMES, ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"), strict=True))
TIME_CHOICES = [f"{h:02d}:{m:02d}" for h in range(24) for m in (0, 30)]


@dataclass
class Form:
    enabled: bool = True
    mode: str = "bottle"
    interval_minutes: int = 60
    sound: bool = True
    volume: int = 70
    sound_file: str | None = None
    auto_dismiss_seconds: float = DEFAULT_AUTO_HIDE
    position: str = "bottom-right"
    bottle_size: str = "medium"
    gnome_message: str = "Time for a sip of water!"
    gnome_size: str = "medium"
    gnome_hop: bool = True
    disco_lights: bool = True
    quiet_enabled: bool = False
    quiet_start: str = "22:00"
    quiet_end: str = "08:00"
    days: set[str] = field(default_factory=lambda: set(DAY_NAMES))


def form_from_settings(s: Settings) -> Form:
    quiet = s.schedule.quiet_hours
    return Form(
        enabled=s.enabled,
        mode=s.mode,
        interval_minutes=s.interval_minutes,
        sound=s.sound,
        volume=s.volume,
        sound_file=s.sound_file,
        # 0 ("wait for a click") is no longer offered in the window: show the default instead
        auto_dismiss_seconds=s.popup.auto_dismiss_seconds or DEFAULT_AUTO_HIDE,
        position=s.popup.position,
        bottle_size=s.appearance.size,
        gnome_message=s.gnome.message,
        gnome_size=s.gnome.size,
        gnome_hop=s.gnome.hop,
        disco_lights=s.disco.lights,
        quiet_enabled=quiet is not None,
        quiet_start=quiet.start.strftime("%H:%M") if quiet else "22:00",
        quiet_end=quiet.end.strftime("%H:%M") if quiet else "08:00",
        days=set(s.schedule.days),
    )


def apply_form(raw: Any, form: Form) -> dict[str, Any]:
    """Return a copy of ``raw`` (settings.json data) updated with the form's values."""
    data: dict[str, Any] = copy.deepcopy(raw) if isinstance(raw, dict) else {}

    def put(path: str, value: Any) -> None:
        *parents, key = path.split(".")
        node = data
        for name in parents:
            if not isinstance(node.get(name), dict):
                node[name] = {}
            node = node[name]
        node[key] = value

    for retired in RETIRED_KEYS:  # tidy options that no longer exist
        *parents, key = retired.split(".")
        node = data
        for name in parents:
            node = node.get(name) if isinstance(node, dict) else None
        if isinstance(node, dict):
            node.pop(key, None)

    put("enabled", form.enabled)
    put("mode", form.mode)
    put("interval_minutes", form.interval_minutes)
    put("sound", form.sound)
    put("volume", form.volume)
    put("sound_file", form.sound_file)
    put("popup.auto_dismiss_seconds", form.auto_dismiss_seconds)
    put("popup.position", form.position)
    put("appearance.size", form.bottle_size)
    put("gnome.message", form.gnome_message)
    put("gnome.size", form.gnome_size)
    put("gnome.hop", form.gnome_hop)
    put("disco.lights", form.disco_lights)
    put("schedule.quiet_hours", {"start": form.quiet_start, "end": form.quiet_end} if form.quiet_enabled else None)
    put("schedule.days", [d for d in DAY_NAMES if d in form.days])
    return data


def validate_form(form: Form) -> list[str]:
    """Problems in plain language, ready to show to the user."""
    problems = []
    if not 1 <= form.interval_minutes <= 1440:
        problems.append("The reminder interval must be between 1 and 1440 minutes.")
    if form.quiet_enabled:
        for label, value in (("start", form.quiet_start), ("end", form.quiet_end)):
            try:
                parse_clock(value)
            except ConfigError:
                problems.append(f"The quiet time {label} '{value}' is not a time like 22:00.")
        if form.quiet_start == form.quiet_end:
            problems.append("The quiet time starts and ends at the same moment.")
    if not form.days:
        problems.append("Pick at least one day to be reminded on.")
    if len(form.gnome_message) > 80:
        problems.append("The gnome's message can be at most 80 characters.")
    if not problems:
        _, warnings = parse_settings(apply_form({}, form))
        problems += warnings
    return problems
