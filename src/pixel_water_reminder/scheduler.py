"""Windows Task Scheduler integration (through register_task.ps1).

The same script is used by the installer, so there is exactly one place that
defines what the scheduled task looks like.
"""

from __future__ import annotations

import logging
import subprocess
import sys
from pathlib import Path

from . import APP_NAME

log = logging.getLogger(__name__)
TASK_NAME = APP_NAME
_NO_WINDOW = 0x08000000  # CREATE_NO_WINDOW: no console flashing up


def is_supported() -> bool:
    return sys.platform == "win32"


def task_script() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / "register_task.ps1"
    return Path(__file__).resolve().parents[2] / "packaging" / "register_task.ps1"  # running from source


def is_registered() -> bool:
    if not is_supported():
        return False
    result = subprocess.run(
        ["schtasks", "/Query", "/TN", TASK_NAME], capture_output=True, creationflags=_NO_WINDOW, check=False
    )
    return result.returncode == 0


def register(minutes: int) -> tuple[bool, str]:
    """(Re)create the scheduled task. Returns (success, message for the user)."""
    if not is_supported():
        return False, "Reminders are scheduled by Windows; on this computer you can only preview them."
    script = task_script()
    if not script.exists():
        return False, f"Could not find {script.name}; please reinstall the app."
    command = [
        "powershell.exe",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(script),
        "-Minutes",
        str(minutes),
    ]
    if getattr(sys, "frozen", False):
        command += ["-Exe", sys.executable]
    try:
        result = subprocess.run(
            command, capture_output=True, text=True, timeout=60, creationflags=_NO_WINDOW, check=False
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        log.error("register_task.ps1 failed: %s", exc)
        return False, f"Could not update the reminder schedule ({exc})."
    if result.returncode != 0:
        log.error("register_task.ps1 exit %s: %s", result.returncode, result.stderr.strip())
        return False, "Could not update the reminder schedule. Details are in the log file."
    log.info(result.stdout.strip())
    return True, f"Reminders scheduled every {minutes} minutes."
