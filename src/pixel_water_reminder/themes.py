"""Turn settings into a concrete plan for one popup (a PopupSpec).

This is where the modes differ:

* bottle: slides in at a screen corner (all the popup/animation/appearance settings apply)
* gnome:  pops up in the middle of the screen, hops around, says something,
          and plays its own sound

To add another mode: add its name to ``config.MODES``, give it a settings
section if it needs one, and add a ``_<mode>_spec`` function below.
"""

from __future__ import annotations

import logging
import random
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from . import paths, winapi
from .config import SIZES, Settings
from .sprite import Sprite, SpriteError

log = logging.getLogger(__name__)

# Hidden surprise: in bottle mode, this % of reminders is a gnome instead. He
# stays this many seconds and cannot be clicked away. Deliberately not a setting.
SURPRISE_CHANCE = 20
SURPRISE_SECONDS = 45

BOTTLE_PIXEL = 5  # screen pixels per art pixel at 100 % display scaling, medium size
GNOME_PIXEL = 8


@dataclass(frozen=True)
class PopupSpec:
    sprite: Sprite
    scale: int
    position: str  # bottom-right ... or center
    margin: int
    entrance: str  # auto, left, right, top, bottom, none, pop
    in_ms: int
    out_ms: int
    easing_in: str
    easing_out: str
    fps: int
    auto_dismiss_seconds: float
    message: str = ""
    hop: bool = False
    clickable: bool = True  # False: ignores clicks and leaves after auto_dismiss_seconds


def roll_surprise(settings: Settings, roll: Callable[[], float] = random.random) -> bool:
    """True when this bottle-mode reminder should be a surprise gnome."""
    return settings.mode == "bottle" and roll() * 100 < SURPRISE_CHANCE


def build_spec(
    settings: Settings, base_dir: Path, sprite_override: Path | None = None, surprise: bool = False
) -> tuple[PopupSpec, list[str]]:
    if surprise:
        spec, warnings = _gnome_spec(settings, base_dir, None)
        return replace(spec, auto_dismiss_seconds=SURPRISE_SECONDS, clickable=False), warnings
    if settings.mode == "gnome":
        return _gnome_spec(settings, base_dir, sprite_override)
    return _bottle_spec(settings, base_dir, sprite_override)


def _bottle_spec(settings: Settings, base_dir: Path, override: Path | None) -> tuple[PopupSpec, list[str]]:
    app = settings.appearance
    custom = override or (paths.expand_user_path(app.sprite, base_dir) if app.sprite else None)
    sprite, warnings = load_sprite(custom, paths.DEFAULT_SPRITE, app.palette)
    anim = settings.animation
    spec = PopupSpec(
        sprite=sprite,
        scale=resolve_scale(app.scale, app.size, BOTTLE_PIXEL),
        position=settings.popup.position,
        margin=settings.popup.margin,
        entrance=anim.slide_from,
        in_ms=anim.slide_in_ms,
        out_ms=anim.slide_out_ms,
        easing_in=anim.easing_in,
        easing_out=anim.easing_out,
        fps=anim.fps,
        auto_dismiss_seconds=settings.popup.auto_dismiss_seconds,
    )
    return spec, warnings


def _gnome_spec(settings: Settings, base_dir: Path, override: Path | None) -> tuple[PopupSpec, list[str]]:
    gnome = settings.gnome
    sprite, warnings = load_sprite(override, paths.GNOME_SPRITE, {})
    spec = PopupSpec(
        sprite=sprite,
        scale=resolve_scale("auto", gnome.size, GNOME_PIXEL),
        position="center",
        margin=0,
        entrance="pop",
        in_ms=450,
        out_ms=260,
        easing_in="back_out",
        easing_out="cubic_in",
        fps=max(30, settings.animation.fps),
        auto_dismiss_seconds=settings.popup.auto_dismiss_seconds,
        message=gnome.message,
        hop=gnome.hop,
    )
    return spec, warnings


def load_sprite(custom: Path | None, default: Path, palette: dict[str, str]) -> tuple[Sprite, list[str]]:
    """Load ``custom`` if given, falling back to ``default`` on any error."""
    if custom is not None:
        try:
            return Sprite.load(custom, palette)
        except SpriteError as exc:
            log.error("custom sprite not used: %s", exc)
    return Sprite.load(default, palette)


def resolve_scale(scale: int | str, size: str, base_pixel: int) -> int:
    if scale != "auto":
        return int(scale)
    return max(1, round(base_pixel * SIZES[size] * winapi.system_dpi() / 96))


def resolve_sound(settings: Settings, base_dir: Path, gnome: bool | None = None) -> Path:
    """The gnome always has his own sound; the bottle uses ``sound_file`` or the built-in chime."""
    if gnome if gnome is not None else settings.mode == "gnome":
        return paths.GNOME_SOUND
    if gnome is None and settings.mode == "disco":
        return paths.DISCO_SOUND
    if settings.sound_file:
        return paths.expand_user_path(settings.sound_file, base_dir)
    return paths.DEFAULT_SOUND
