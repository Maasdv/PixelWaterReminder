"""Filesystem locations used by the app."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from . import APP_NAME

#: Environment variable that points the app at a different settings file.
CONFIG_ENV_VAR = "PIXELWATER_CONFIG"

#: Files shipped with the package (sprites, default sound). Under PyInstaller,
#: ``__file__`` lives in ``_internal/pixel_water_reminder/`` and the spec file
#: copies the assets next to it, so the same lookup works frozen and unfrozen.
ASSETS_DIR = Path(__file__).resolve().parent / "assets"
SPRITES_DIR = ASSETS_DIR / "sprites"
DEFAULT_SPRITE = SPRITES_DIR / "bottle.json"
GNOME_SPRITE = SPRITES_DIR / "gnome.json"
DISCO_BALL_SPRITE = SPRITES_DIR / "disco_ball.json"
DEFAULT_SOUND = ASSETS_DIR / "notify.wav"
GNOME_SOUND = ASSETS_DIR / "gnome.wav"
# Surprise gnome: gnome.wav bass-boosted with
#   ffmpeg -i gnome.wav -af "equalizer=f=90:t=o:w=2:g=18,equalizer=f=220:t=o:w=1.5:g=10,
#          volume=4dB,asoftclip=type=tanh,alimiter=limit=0.97:level=disabled" gnome_bass.wav
SURPRISE_SOUND = ASSETS_DIR / "gnome_bass.wav"
DISCO_SOUND = ASSETS_DIR / "disco.wav"  # tools/make_disco_mix.py


def data_dir() -> Path:
    """Per-user folder for settings and logs.

    Windows: ``%LOCALAPPDATA%\\PixelWaterReminder`` (unchanged from 1.0, so
    existing settings keep working). Elsewhere: ``$XDG_CONFIG_HOME`` or
    ``~/.config``, which is only used when developing on Linux or macOS.
    """
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / APP_NAME


def default_config_path() -> Path:
    override = os.environ.get(CONFIG_ENV_VAR)
    return Path(override).expanduser() if override else data_dir() / "settings.json"


def log_path() -> Path:
    return data_dir() / "reminder.log"


def expand_user_path(value: str, relative_to: Path | None = None) -> Path:
    """Expand ``%VARS%``/``$VARS`` and ``~``; resolve relative paths against
    ``relative_to`` (normally the folder that holds settings.json)."""
    path = Path(os.path.expandvars(os.path.expanduser(value)))
    if not path.is_absolute() and relative_to is not None:
        path = relative_to / path
    return path
