"""Settings: schema, defaults, validation and the settings.json file.

Every option is declared once below as a dataclass field with a parser. That
single declaration gives you the default value, validation, the entry that
``--init-config`` writes into settings.json, and typo detection for unknown
keys. To add a new option, add one ``option(...)`` line to the right section
and read it where you need it.

Compatibility: the four 1.0 keys (``enabled``, ``sound``, ``volume``,
``interval_minutes``) stay at the top level with the same meaning, so an
existing settings.json, a dashboard that writes it, and register_task.ps1 all
keep working. Keys starting with ``_`` or ``$`` are ignored, so you can use
``"_note": "..."`` entries as comments.

Invalid values never crash the popup: they are logged and replaced by their
default.
"""

from __future__ import annotations

import difflib
import json
import math
import os
import re
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field, fields
from datetime import datetime, time
from pathlib import Path
from typing import Any

from .easing import EASINGS


class ConfigError(ValueError):
    """A single invalid setting value. The message is shown to the user."""


# --------------------------------------------------------------------------
# Value parsers. Each takes the raw JSON value and returns the parsed value or
# raises ConfigError with a short, human-readable reason.
# --------------------------------------------------------------------------

Parser = Callable[[Any], Any]


def parse_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    raise ConfigError("expected true or false")


def int_range(lo: int, hi: int, *, clamp: bool = False) -> Parser:
    def parse(value: Any) -> int:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ConfigError(f"expected a whole number from {lo} to {hi}")
        number = round(value)
        if clamp:
            return max(lo, min(hi, number))
        if not lo <= number <= hi:
            raise ConfigError(f"{number} is outside the allowed range {lo}..{hi}")
        return number

    return parse


def number_range(lo: float, hi: float) -> Parser:
    def parse(value: Any) -> float:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ConfigError(f"expected a number from {lo} to {hi}")
        if not lo <= value <= hi:
            raise ConfigError(f"{value} is outside the allowed range {lo}..{hi}")
        return float(value)

    return parse


def choice(*options: str) -> Parser:
    def parse(value: Any) -> str:
        if isinstance(value, str) and value.strip().lower() in options:
            return value.strip().lower()
        raise ConfigError("expected one of: " + ", ".join(options))

    return parse


def optional_str(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        return value.strip() or None
    raise ConfigError("expected a text value or null")


def text(max_length: int) -> Parser:
    def parse(value: Any) -> str:
        if not isinstance(value, str):
            raise ConfigError("expected text in quotes")
        value = " ".join(value.split())
        if len(value) > max_length:
            raise ConfigError(f"text is longer than {max_length} characters")
        return value

    return parse


def parse_scale(value: Any) -> int | str:
    if value == "auto":
        return "auto"
    try:
        return int_range(1, 64)(value)
    except ConfigError:
        raise ConfigError('expected "auto" or a whole number from 1 to 64') from None


_HEX_COLOR = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")


def parse_color(value: Any) -> str:
    if not isinstance(value, str) or not _HEX_COLOR.match(value.strip()):
        raise ConfigError(f'{value!r} is not a color like "#3f7bc0"')
    value = value.strip().lower()
    if len(value) == 4:  # #abc -> #aabbcc
        value = "#" + "".join(c * 2 for c in value[1:])
    return value


def parse_palette(value: Any) -> dict[str, str]:
    if not isinstance(value, dict):
        raise ConfigError('expected an object like {"cap": "#1f9d55"}')
    return {str(name): parse_color(color) for name, color in value.items()}


def parse_clock(value: Any) -> time:
    if isinstance(value, str):
        match = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*", value)
        if match and int(match[1]) < 24 and int(match[2]) < 60:
            return time(int(match[1]), int(match[2]))
    raise ConfigError(f'{value!r} is not a time like "22:30"')


@dataclass(frozen=True)
class QuietHours:
    """A daily window without popups. ``end`` before ``start`` wraps past midnight."""

    start: time
    end: time

    def contains(self, moment: time) -> bool:
        if self.start <= self.end:
            return self.start <= moment < self.end
        return moment >= self.start or moment < self.end


def parse_quiet_hours(value: Any) -> QuietHours | None:
    if value is None:
        return None
    if isinstance(value, dict) and set(value) == {"start", "end"}:
        return QuietHours(parse_clock(value["start"]), parse_clock(value["end"]))
    raise ConfigError('expected null or {"start": "22:00", "end": "08:00"}')


def dump_quiet_hours(value: QuietHours | None) -> dict[str, str] | None:
    if value is None:
        return None
    return {"start": value.start.strftime("%H:%M"), "end": value.end.strftime("%H:%M")}


DAY_NAMES = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_DAY_ALIASES = {"all": DAY_NAMES, "weekdays": DAY_NAMES[:5], "weekends": DAY_NAMES[5:]}


def parse_days(value: Any) -> tuple[str, ...]:
    if isinstance(value, str) and value.lower() in _DAY_ALIASES:
        return _DAY_ALIASES[value.lower()]
    if isinstance(value, list) and value:
        wanted = {str(day).strip().lower()[:3] for day in value}
        if wanted <= set(DAY_NAMES):
            return tuple(day for day in DAY_NAMES if day in wanted)
    raise ConfigError('expected "all", "weekdays", "weekends" or a list like ["mon", "tue"]')


def _identity(value: Any) -> Any:
    return value


def option(default: Any, parse: Parser, dump: Callable[[Any], Any] = _identity, *, factory: bool = False) -> Any:
    """Declare a setting: its default, its parser and how it is written back to JSON."""
    meta = {"parse": parse, "dump": dump}
    if factory:
        return field(default_factory=default, metadata=meta)
    return field(default=default, metadata=meta)


def section(cls: type) -> Any:
    """Declare a nested group of settings (a JSON object in settings.json)."""
    return field(default_factory=cls, metadata={"section": cls})


# --------------------------------------------------------------------------
# The schema. Defaults reproduce the 1.0 look and behaviour exactly.
# --------------------------------------------------------------------------

MODES = ("bottle", "gnome", "disco")
POSITIONS = ("bottom-right", "bottom-left", "top-right", "top-left", "center")
SIZES = {"small": 0.6, "medium": 1.0, "large": 1.5, "huge": 2.0}
SLIDE_FROM = ("auto", "left", "right", "top", "bottom", "none", "pop")


@dataclass(frozen=True)
class PopupConfig:
    position: str = option("bottom-right", choice(*POSITIONS))
    margin: int = option(40, int_range(0, 2000))  # px between the art and the screen edge
    auto_dismiss_seconds: float = option(10, number_range(0, 86_400))  # seconds on screen; 0 = wait for a click


@dataclass(frozen=True)
class AnimationConfig:
    slide_from: str = option("auto", choice(*SLIDE_FROM))  # auto = the nearest left/right edge
    slide_in_ms: int = option(700, int_range(0, 10_000))
    slide_out_ms: int = option(450, int_range(0, 10_000))
    easing_in: str = option("cubic_out", choice(*EASINGS))
    easing_out: str = option("cubic_in", choice(*EASINGS))
    fps: int = option(30, int_range(5, 240))


@dataclass(frozen=True)
class AppearanceConfig:
    sprite: str | None = option(None, optional_str)  # path to a sprite .json; null = built-in bottle
    size: str = option("medium", choice(*SIZES))  # used when scale is "auto"
    scale: int | str = option("auto", parse_scale)  # screen pixels per art pixel; auto = size x DPI
    palette: dict[str, str] = option(dict, parse_palette, factory=True)  # e.g. {"cap": "#1f9d55"}


@dataclass(frozen=True)
class GnomeConfig:
    """Gnome mode: a gnome pops up in the middle of the screen."""

    message: str = option("Time for a sip of water!", text(80))  # speech bubble; "" = no bubble
    size: str = option("medium", choice(*SIZES))
    hop: bool = option(True, parse_bool)  # hop around while waiting


@dataclass(frozen=True)
class DiscoConfig:
    """Disco mode: the gnome and the bottle dance across the screen together."""

    lights: bool = option(True, parse_bool)  # coloured light show over the whole screen (slow, no strobe)


@dataclass(frozen=True)
class ScheduleConfig:
    quiet_hours: QuietHours | None = option(None, parse_quiet_hours, dump_quiet_hours)
    days: tuple[str, ...] = option(DAY_NAMES, parse_days, list)

    def is_active(self, now: datetime) -> bool:
        if DAY_NAMES[now.weekday()] not in self.days:
            return False
        return not (self.quiet_hours and self.quiet_hours.contains(now.time()))


@dataclass(frozen=True)
class Settings:
    # 1.0 keys: same names, same meaning.
    enabled: bool = option(True, parse_bool)
    sound: bool = option(True, parse_bool)
    volume: int = option(70, int_range(0, 100, clamp=True))
    interval_minutes: int = option(60, int_range(1, 1440))  # read by register_task.ps1
    # New in 1.1 / 1.2
    mode: str = option("bottle", choice(*MODES))  # "gnome" or "disco" switch the whole reminder
    sound_file: str | None = option(
        None, optional_str
    )  # bottle sound (.wav); null = built-in. The gnome always uses his own
    log_level: str = option("info", choice("debug", "info", "warning", "error"))
    popup: PopupConfig = section(PopupConfig)
    animation: AnimationConfig = section(AnimationConfig)
    appearance: AppearanceConfig = section(AppearanceConfig)
    schedule: ScheduleConfig = section(ScheduleConfig)
    gnome: GnomeConfig = section(GnomeConfig)
    disco: DiscoConfig = section(DiscoConfig)


# --------------------------------------------------------------------------
# Parsing and serialising
# --------------------------------------------------------------------------


#: Options that existed in an earlier build. Ignored without a warning so old
#: settings files stay clean; the settings window removes them on save.
RETIRED_KEYS = frozenset({"gnome.surprise_chance"})


def _parse_section(cls: type, raw: dict[str, Any], prefix: str, warnings: list[str]) -> Any:
    known = {f.name: f for f in fields(cls)}
    values: dict[str, Any] = {}
    for key, value in raw.items():
        if key.startswith(("_", "$")) or f"{prefix}{key}" in RETIRED_KEYS:
            continue  # comment / schema keys / retired options
        spec = known.get(key)
        if spec is None:
            hint = difflib.get_close_matches(key, known, n=1)
            warnings.append(
                f"{prefix}{key}: unknown setting, ignored" + (f" (did you mean {hint[0]!r}?)" if hint else "")
            )
            continue
        if "section" in spec.metadata:
            if isinstance(value, dict):
                values[key] = _parse_section(spec.metadata["section"], value, f"{prefix}{key}.", warnings)
            else:
                warnings.append(f"{prefix}{key}: expected an object {{...}}, using defaults")
            continue
        try:
            values[key] = spec.metadata["parse"](value)
        except ConfigError as exc:
            default = spec.default_factory() if callable(spec.default_factory) else spec.default
            shown = json.dumps(spec.metadata["dump"](default))
            warnings.append(f"{prefix}{key}: {exc}; using default {shown}")
    return cls(**values)


def parse_settings(raw: Any) -> tuple[Settings, list[str]]:
    """Turn a decoded settings.json object into Settings plus a list of warnings."""
    warnings: list[str] = []
    if not isinstance(raw, dict):
        return Settings(), ["settings file must contain a JSON object {...}; using all defaults"]
    return _parse_section(Settings, raw, "", warnings), warnings


def to_dict(obj: Any) -> dict[str, Any]:
    """Serialise Settings (or a section) to plain JSON data."""
    out: dict[str, Any] = {}
    for spec in fields(obj):
        value = getattr(obj, spec.name)
        out[spec.name] = to_dict(value) if "section" in spec.metadata else spec.metadata["dump"](value)
    return out


@dataclass(frozen=True)
class LoadedSettings:
    settings: Settings
    path: Path
    warnings: list[str]
    exists: bool

    @property
    def base_dir(self) -> Path:
        """Relative paths in the settings (sprite, sound_file) resolve from here."""
        return self.path.parent


def load_settings(path: Path) -> LoadedSettings:
    """Read settings.json. Never raises: problems become warnings and defaults."""
    try:
        text = path.read_text(encoding="utf-8-sig")  # PowerShell likes to write a BOM
    except FileNotFoundError:
        return LoadedSettings(Settings(), path, [], exists=False)
    except OSError as exc:
        return LoadedSettings(Settings(), path, [f"cannot read {path}: {exc}; using all defaults"], exists=True)
    try:
        raw = json.loads(text)
    except json.JSONDecodeError as exc:
        msg = f"{path.name} line {exc.lineno} column {exc.colno}: {exc.msg}; using all defaults"
        return LoadedSettings(Settings(), path, [msg], exists=True)
    settings, warnings = parse_settings(raw)
    return LoadedSettings(settings, path, warnings, exists=True)


def _fill_missing(target: dict[str, Any], defaults: dict[str, Any]) -> bool:
    changed = False
    for key, value in defaults.items():
        if key not in target:
            target[key] = value
            changed = True
        elif isinstance(value, dict) and isinstance(target[key], dict) and value:
            changed |= _fill_missing(target[key], value)
    return changed


def init_config_file(path: Path) -> str:
    """Create settings.json with every option, or add options missing from an
    existing file. Existing values are never changed. Returns a status message."""
    defaults = to_dict(Settings())
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError) as exc:
            return f"Left {path} untouched: it could not be read ({exc})."
        if not isinstance(data, dict):
            return f"Left {path} untouched: it does not contain a JSON object."
        if not _fill_missing(data, defaults):
            return f"{path} already lists every option."
        write_json_atomic(path, data)
        return f"Added the missing options to {path}."
    write_json_atomic(path, defaults)
    return f"Created {path}."


def write_json_atomic(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".settings-", suffix=".json", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(data, handle, indent=2)
            handle.write("\n")
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
