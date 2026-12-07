"""Reminder sound with volume control.

winsound can only play WAV data, and it cannot play from memory
asynchronously, so playback runs on a daemon thread. If the file cannot be
used, the Windows "asterisk" system sound plays instead.
"""

from __future__ import annotations

import contextlib
import io
import logging
import sys
import threading
import time
import wave
from array import array
from pathlib import Path

try:
    import winsound
except ImportError:  # not on Windows: the popup still works, silently
    winsound = None

log = logging.getLogger(__name__)

# Sample width in bytes -> (array typecode, midpoint). 8-bit WAV is unsigned.
_SAMPLE_FORMATS = {1: ("B", 128), 2: ("h", 0), 4: ("i", 0)}


def scale_volume(frames: bytes, sample_width: int, volume: int) -> bytes:
    """Scale PCM samples. ``volume`` is 0-100 on a perceptual (squared) curve."""
    if volume >= 100:
        return frames
    fmt = _SAMPLE_FORMATS.get(sample_width)
    if fmt is None:
        log.warning("cannot change the volume of %d-bit audio; playing it at full volume", sample_width * 8)
        return frames
    typecode, mid = fmt
    gain = (volume / 100) ** 2
    samples = array(typecode, frames)
    if sys.byteorder == "big" and sample_width > 1:
        samples.byteswap()  # WAV data is little-endian
    scaled = array(typecode, (int((s - mid) * gain) + mid for s in samples))
    if sys.byteorder == "big" and sample_width > 1:
        scaled.byteswap()
    return scaled.tobytes()


def load_wav(path: Path, volume: int) -> bytes:
    """Return an in-memory WAV file with the volume applied."""
    with wave.open(str(path), "rb") as src:
        params = src.getparams()
        frames = src.readframes(src.getnframes())
    out = io.BytesIO()
    with wave.open(out, "wb") as dst:
        dst.setparams(params)
        dst.writeframes(scale_volume(frames, params.sampwidth, volume))
    return out.getvalue()


def play(path: Path, volume: int, repeat_seconds: float = 0) -> None:
    """Start playing ``path`` in the background. Never raises.

    With ``repeat_seconds`` the sound plays over and over until that much time
    has passed (the last repeat may be cut off when the app exits).
    """
    if winsound is None or volume <= 0:
        return
    try:
        data = load_wav(path, volume)
    except (OSError, EOFError, wave.Error) as exc:
        log.warning("cannot play %s (%s); using the system sound", path, exc)
        _system_sound()
        return
    deadline = time.monotonic() + repeat_seconds
    threading.Thread(target=_play_memory, args=(data, deadline), name="sound", daemon=True).start()


def _play_memory(data: bytes, deadline: float) -> None:
    try:
        while True:
            winsound.PlaySound(data, winsound.SND_MEMORY)  # blocks until the sound ends
            if time.monotonic() >= deadline:
                break
    except RuntimeError as exc:
        log.warning("sound playback failed: %s", exc)


def _system_sound() -> None:
    with contextlib.suppress(RuntimeError):
        winsound.PlaySound("SystemAsterisk", winsound.SND_ALIAS | winsound.SND_ASYNC)
