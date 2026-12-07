"""Mix the disco loop: the gnome + the bottle chime on a 120 BPM four-on-the-floor kick.

    python tools/make_disco_mix.py        # writes src/pixel_water_reminder/assets/disco.wav

The result is one bar (4 beats = 2 seconds) that loops seamlessly: anything
ringing past the end of the bar is wrapped around to its start. Re-run this
after replacing gnome.wav or notify.wav. Standard library only.
"""

from __future__ import annotations

import array
import math
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "src" / "pixel_water_reminder" / "assets"
RATE = 44_100
BPM = 120
BAR = 4 * 60 / BPM  # seconds

# (sound, start in beats, level)
LAYERS = [
    ("gnome.wav", 0, 0.85),
    ("notify.wav", 0, 0.55),
    ("notify.wav", 2, 0.45),
]
KICK_LEVEL = 0.9


def load_mono(path: Path) -> list[float]:
    with wave.open(str(path)) as w:
        if w.getsampwidth() != 2:
            raise SystemExit(f"{path.name}: only 16-bit WAV is supported")
        rate, channels = w.getframerate(), w.getnchannels()
        data = array.array("h", w.readframes(w.getnframes()))
    mono = [sum(data[i : i + channels]) / channels / 32768 for i in range(0, len(data), channels)]
    if rate != RATE:  # simple linear resample
        ratio = rate / RATE
        mono = [mono[min(int(i * ratio), len(mono) - 1)] for i in range(int(len(mono) / ratio))]
    return mono


def kick() -> list[float]:
    """A short synthetic kick drum: a pitch drop from 130 Hz to 45 Hz."""
    out, phase = [], 0.0
    for i in range(int(0.22 * RATE)):
        t = i / RATE
        freq = 45 + 85 * math.exp(-t / 0.03)
        phase += 2 * math.pi * freq / RATE
        out.append(math.sin(phase) * math.exp(-t / 0.09) * min(1.0, t / 0.002))
    return out


def mix() -> list[float]:
    length = int(BAR * RATE)
    bar = [0.0] * length

    def add(samples: list[float], start_beat: float, level: float) -> None:
        start = int(start_beat * 60 / BPM * RATE)
        for i, s in enumerate(samples):
            bar[(start + i) % length] += s * level  # wrap the tail: seamless loop

    for name, beat, level in LAYERS:
        add(load_mono(ASSETS / name), beat, level)
    drum = kick()
    for beat in range(4):
        add(drum, beat, KICK_LEVEL)
    peak = max(abs(s) for s in bar) or 1.0
    return [s / peak * 0.9 for s in bar]


def main() -> int:
    out = ASSETS / "disco.wav"
    samples = mix()
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(array.array("h", (int(s * 32767) for s in samples)).tobytes())
    print(f"wrote {out} ({len(samples) / RATE:.2f} s loop)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
