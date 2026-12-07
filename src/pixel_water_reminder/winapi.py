"""Thin, typed wrappers around the few Win32 calls the popup needs.

Every function is a harmless no-op on other platforms, so the popup can be
developed and tested on Linux/macOS too (without the Windows-only effects).

Compared with 1.0, all functions declare ``argtypes``/``restype``. Without
them ctypes treats every handle as a 32-bit C ``int``, which can silently
truncate HWNDs and HANDLEs in a 64-bit process.
"""

from __future__ import annotations

import logging
import sys
from typing import NamedTuple

log = logging.getLogger(__name__)
IS_WINDOWS = sys.platform == "win32"

if IS_WINDOWS:
    import ctypes
    from ctypes import wintypes

    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    _user32.SystemParametersInfoW.argtypes = [wintypes.UINT, wintypes.UINT, wintypes.LPVOID, wintypes.UINT]
    _user32.SystemParametersInfoW.restype = wintypes.BOOL
    _user32.GetParent.argtypes = [wintypes.HWND]
    _user32.GetParent.restype = wintypes.HWND
    _user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    _user32.GetWindowLongW.restype = wintypes.LONG
    _user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.LONG]
    _user32.SetWindowLongW.restype = wintypes.LONG
    _user32.SetWindowPos.argtypes = [
        wintypes.HWND,
        wintypes.HWND,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.UINT,
    ]
    _user32.SetWindowPos.restype = wintypes.BOOL
    _user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    _user32.FindWindowW.restype = wintypes.HWND
    _user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    _user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    _kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    _kernel32.CreateMutexW.restype = wintypes.HANDLE
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel32.CloseHandle.restype = wintypes.BOOL

SPI_GETWORKAREA = 0x0030
GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080  # no taskbar button, not in Alt+Tab
WS_EX_APPWINDOW = 0x00040000
WS_EX_NOACTIVATE = 0x08000000  # clicking the popup does not steal focus
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020  # with LAYERED: mouse clicks go to whatever is underneath
HWND_TOPMOST = -1
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE, SWP_SHOWWINDOW = 0x0001, 0x0002, 0x0010, 0x0040
ERROR_ALREADY_EXISTS = 183
PROCESS_PER_MONITOR_DPI_AWARE = 2


class Rect(NamedTuple):
    left: int
    top: int
    right: int
    bottom: int


def enable_dpi_awareness() -> None:
    """Opt into real pixels so the art is crisp on scaled (125%, 150%...) displays.

    Must run before any window is created. Failing is harmless: Windows then
    bitmap-stretches the popup, as 1.0 did.
    """
    if not IS_WINDOWS:
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(PROCESS_PER_MONITOR_DPI_AWARE)
    except (AttributeError, OSError):
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except (AttributeError, OSError):
            log.debug("DPI awareness not available")


def system_dpi() -> int:
    if IS_WINDOWS:
        try:
            return int(ctypes.windll.user32.GetDpiForSystem()) or 96
        except (AttributeError, OSError):
            pass
    return 96


def work_area() -> Rect | None:
    """Desktop area of the primary monitor, excluding the taskbar."""
    if not IS_WINDOWS:
        return None
    rect = wintypes.RECT()
    if not _user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(rect), 0):
        log.warning("SystemParametersInfoW(SPI_GETWORKAREA) failed: error %d", ctypes.get_last_error())
        return None
    return Rect(rect.left, rect.top, rect.right, rect.bottom)


def make_click_through(tk_window_id: int) -> None:
    """Like make_notification_window, and clicks pass through to the windows below."""
    make_notification_window(tk_window_id, extra_style=WS_EX_LAYERED | WS_EX_TRANSPARENT)


def make_notification_window(tk_window_id: int, extra_style: int = 0) -> None:
    """Turn a Tk toplevel into a topmost tool window that never takes focus."""
    if not IS_WINDOWS:
        return
    hwnd = _user32.GetParent(tk_window_id)  # Tk's winfo_id() is the inner client window
    if not hwnd:
        log.warning("could not find the popup's top-level window")
        return
    style = _user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    style = (style | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | extra_style) & ~WS_EX_APPWINDOW
    _user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)
    flags = SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW
    if not _user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, flags):
        log.warning("SetWindowPos failed: error %d", ctypes.get_last_error())


def focus_window(*titles: str) -> bool:
    """Bring an already-open window (by exact title) to the front."""
    if not IS_WINDOWS:
        return False
    for title in titles:
        hwnd = _user32.FindWindowW(None, title)
        if hwnd:
            _user32.ShowWindow(hwnd, 9)  # SW_RESTORE
            _user32.SetForegroundWindow(hwnd)
            return True
    return False


class SingleInstance:
    """Named-mutex guard so manual test runs never stack popups.

    Task Scheduler already ignores new starts while a popup is open
    (``-MultipleInstances IgnoreNew``); this also covers double-clicks,
    the installer's "test" checkbox and running from a terminal.
    """

    def __init__(self, name: str) -> None:
        self._name = f"Local\\{name}"
        self._handle = None
        self.acquired = True

    def __enter__(self) -> SingleInstance:
        if IS_WINDOWS:
            self._handle = _kernel32.CreateMutexW(None, False, self._name)
            self.acquired = bool(self._handle) and ctypes.get_last_error() != ERROR_ALREADY_EXISTS
        return self

    def __exit__(self, *exc: object) -> None:
        if self._handle:
            _kernel32.CloseHandle(self._handle)
            self._handle = None
