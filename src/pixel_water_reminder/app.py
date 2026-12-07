"""Command-line entry point.

    PixelWaterReminder.exe                  open the settings window
    PixelWaterReminder.exe --remind         show a reminder (what Task Scheduler runs)
    PixelWaterReminder.exe --test           show one now, ignoring "enabled" and the schedule
    PixelWaterReminder.exe --preview        show exactly the chosen style now (used by the settings window)
    PixelWaterReminder.exe --sprite F.json  preview a sprite file (implies --test)
    PixelWaterReminder.exe --init-config    write settings.json with every option
    PixelWaterReminder.exe --open-config    open settings.json in your editor
    PixelWaterReminder.exe --check-config   validate settings, sprite and sound
    PixelWaterReminder.exe --config PATH    use another settings file (or set PIXELWATER_CONFIG)

The packaged .exe is a windowed app with no console, so the --*-config
commands report through a small message box. Everything is also logged to
%LOCALAPPDATA%\\PixelWaterReminder\\reminder.log.
"""

from __future__ import annotations

import argparse
import logging
import logging.handlers
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from . import APP_NAME, DISPLAY_NAME, __version__, paths, sound, themes, winapi
from .config import LoadedSettings, init_config_file, load_settings
from .sprite import Sprite, SpriteError

log = logging.getLogger("pixel_water_reminder")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog=APP_NAME, description=f"{DISPLAY_NAME} {__version__}")
    parser.add_argument(
        "--config",
        metavar="PATH",
        help="settings file to use (default: %%LOCALAPPDATA%%\\PixelWaterReminder\\settings.json)",
    )
    parser.add_argument(
        "--remind", action="store_true", help="show a reminder if enabled and scheduled (used by Task Scheduler)"
    )
    parser.add_argument("--test", action="store_true", help="show a popup now, ignoring 'enabled' and the schedule")
    parser.add_argument("--sprite", metavar="PATH", help="preview this sprite file (implies --test)")
    parser.add_argument("--preview", action="store_true", help="show exactly the chosen style now (settings window)")
    commands = parser.add_mutually_exclusive_group()
    commands.add_argument(
        "--init-config", action="store_true", help="create settings.json or add missing options, then exit"
    )
    commands.add_argument(
        "--open-config", action="store_true", help="open settings.json in the default editor, then exit"
    )
    commands.add_argument("--check-config", action="store_true", help="validate settings, sprite and sound, then exit")
    parser.add_argument("--quiet", action="store_true", help="never show a message box (for installers and scripts)")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    config_path = Path(args.config).expanduser() if args.config else paths.default_config_path()
    loaded = load_settings(config_path)
    _setup_logging(loaded.settings.log_level)
    for warning in loaded.warnings:
        log.warning("settings: %s", warning)

    if args.init_config:
        return _report(init_config_file(config_path), quiet=args.quiet)
    if args.open_config:
        return _open_config(config_path)
    if args.check_config:
        return _check_config(loaded, quiet=args.quiet)

    if not (args.remind or args.test or args.preview or args.sprite):
        from .settings_ui import run_settings_window  # imported late: popups never load the settings UI

        return run_settings_window(config_path)

    settings = loaded.settings
    if not (args.test or args.preview or args.sprite):
        if not settings.enabled:
            log.info("reminders are disabled in %s", config_path)
            return 0
        if not settings.schedule.is_active(datetime.now()):
            log.info("quiet time (schedule), no popup")
            return 0

    with winapi.SingleInstance(f"{APP_NAME}.Popup") as instance:
        if not instance.acquired:
            log.info("a popup is already open")
            return 0
        # Real reminders and "Show a reminder now" can be a surprise gnome; the
        # settings window's preview always shows exactly what was picked.
        surprise = (args.remind or args.test) and not args.sprite and themes.roll_surprise(settings)
        _show_popup(loaded, Path(args.sprite) if args.sprite else None, surprise)
    return 0


def _show_popup(loaded: LoadedSettings, sprite_override: Path | None, surprise: bool = False) -> None:
    settings = loaded.settings
    winapi.enable_dpi_awareness()  # before Tk creates any window
    if settings.mode == "disco" and not sprite_override:
        _show_disco(settings)
        return
    spec, warnings = themes.build_spec(settings, loaded.base_dir, sprite_override, surprise=surprise)
    for warning in warnings:
        log.warning("sprite: %s", warning)

    from .popup import Popup  # imported late: disabled/quiet runs never load Tk

    popup = Popup(spec)
    if settings.sound and surprise:  # bass-boosted, over and over while he is on screen
        sound.play(paths.SURPRISE_SOUND, settings.volume, repeat_seconds=themes.SURPRISE_SECONDS)
    elif settings.sound:
        sound.play(themes.resolve_sound(settings, loaded.base_dir), settings.volume)
    kind = "surprise gnome" if surprise else settings.mode
    log.info("%s popup shown (sprite %r, scale %d)", kind, spec.sprite.name, spec.scale)
    popup.run()


def _show_disco(settings) -> None:
    from .disco import DiscoParty  # imported late, like the popup

    seconds = settings.popup.auto_dismiss_seconds or 10
    party = DiscoParty(
        bottle=Sprite.load(paths.DEFAULT_SPRITE)[0],
        gnome=Sprite.load(paths.GNOME_SPRITE)[0],
        ball=Sprite.load(paths.DISCO_BALL_SPRITE)[0],
        bottle_scale=themes.resolve_scale("auto", settings.appearance.size, themes.BOTTLE_PIXEL),
        gnome_scale=themes.resolve_scale("auto", settings.gnome.size, themes.GNOME_PIXEL),
        seconds=seconds,
        lights=settings.disco.lights,
        fps=max(30, settings.animation.fps),
    )
    if settings.sound:  # the bottle chime + the gnome on a beat, looping for the whole party
        sound.play(paths.DISCO_SOUND, settings.volume, repeat_seconds=seconds)
    log.info("disco party for %g s (lights %s)", seconds, "on" if settings.disco.lights else "off")
    party.run()


def _check_config(loaded: LoadedSettings, quiet: bool = False) -> int:
    problems = check_problems(loaded)
    where = loaded.path if loaded.exists else f"{loaded.path} (not created yet, using defaults)"
    if problems:
        return _report(f"Settings: {where}\n\nProblems found:\n- " + "\n- ".join(problems), ok=False, quiet=quiet)
    return _report(f"Settings: {where}\n\nEverything looks good.", quiet=quiet)


def check_problems(loaded: LoadedSettings) -> list[str]:
    """Everything wrong with the settings, the custom sprite and the sound file."""
    settings = loaded.settings
    problems = list(loaded.warnings)
    custom = settings.appearance.sprite
    if custom:
        try:
            problems += Sprite.load(paths.expand_user_path(custom, loaded.base_dir), settings.appearance.palette)[1]
        except SpriteError as exc:
            problems.append(f"sprite: {exc}")
    sound_path = themes.resolve_sound(settings, loaded.base_dir)
    try:
        sound.load_wav(sound_path, settings.volume)
    except Exception as exc:
        problems.append(f"sound_file: cannot use {sound_path}: {exc}")
    return problems


def _open_config(path: Path) -> int:
    if not path.exists():
        init_config_file(path)
    try:
        if sys.platform == "win32":
            os.startfile(path)
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)])
    except OSError as exc:
        return _report(f"Could not open {path}: {exc}", ok=False)
    return 0


# -- plumbing -----------------------------------------------------------------


def _report(message: str, ok: bool = True, quiet: bool = False) -> int:
    """Show a message: on the console if there is one, else in a message box."""
    log.info(message.replace("\n", " "))
    if quiet:
        pass
    elif sys.stdout is not None:
        print(message)
    else:
        import tkinter as tk
        from tkinter import messagebox

        root = tk.Tk()
        root.withdraw()
        (messagebox.showinfo if ok else messagebox.showwarning)(DISPLAY_NAME, message, parent=root)
        root.destroy()
    return 0 if ok else 1


def _setup_logging(level: str) -> None:
    root = logging.getLogger()
    root.setLevel(level.upper())
    for handler in [h for h in root.handlers if getattr(h, "_pwr", False)]:
        root.removeHandler(handler)  # idempotent when main() runs more than once
        handler.close()
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    try:
        paths.log_path().parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.handlers.RotatingFileHandler(
            paths.log_path(), maxBytes=256 * 1024, backupCount=1, encoding="utf-8", delay=True
        )
        file_handler.setFormatter(fmt)
        file_handler._pwr = True
        root.addHandler(file_handler)
    except OSError:
        pass  # logging must never stop the reminder
    if sys.stderr is not None:
        console = logging.StreamHandler()
        console.setLevel(logging.WARNING)  # details go to the log file
        console.setFormatter(fmt)
        console._pwr = True
        root.addHandler(console)

    def excepthook(exc_type, exc, tb):
        log.critical("unhandled error", exc_info=(exc_type, exc, tb))

    sys.excepthook = excepthook
