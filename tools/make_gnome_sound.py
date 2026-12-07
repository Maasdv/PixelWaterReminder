"""Synthesise an alternative gnome sound: a cheeky "hoo-HEE!" and a water "plip".

The app ships with a recorded gnome.wav. This tool makes a synthetic one instead;
to use it, copy the output over src/pixel_water_reminder/assets/gnome.wav or pick
it as your own sound in the settings window.

    python tools/make_gnome_sound.py            # writes build/gnome-synth.wav
    python tools/make_gnome_sound.py --pitch 1.2 --out my_gnome.wav

Everything is generated from scratch (simple formant synthesis), so the sound
is original and free to ship. Tweak the SYLLABLES table to change the voice.
Pure standard library; no numpy needed.
"""

from __future__ import annotations

import argparse
import math
import random
import struct
import wave
from pathlib import Path

RATE = 44_100
ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = ROOT / "build" / "gnome-synth.wav"

# Vowel formants (Hz, bandwidth Hz, gain) for a small, high voice.
VOWELS = {
    "oo": ((330, 70, 1.0), (900, 90, 0.45), (2300, 140, 0.12)),
    "ee": ((300, 60, 1.0), (2400, 120, 0.55), (3100, 160, 0.25)),
}

# start s, duration s, pitch from -> to (Hz), vowel from -> to, loudness
SYLLABLES = [
    (0.00, 0.20, 300, 350, "oo", "oo", 0.75),  # "hoo"
    (0.25, 0.36, 430, 640, "oo", "ee", 1.00),  # "HEE!" (rising, excited)
]
PLIPS = [(0.68, 520, 1500, 0.55), (0.80, 760, 2000, 0.35)]  # start, f from, f to, level


class Resonator:
    """Two-pole band-pass filter for one formant."""

    def __init__(self) -> None:
        self.y1 = self.y2 = 0.0

    def __call__(self, x: float, freq: float, bandwidth: float) -> float:
        r = math.exp(-math.pi * bandwidth / RATE)
        b = 2 * r * math.cos(2 * math.pi * freq / RATE)
        c = -r * r
        y = (1 - r) * x + b * self.y1 + c * self.y2
        self.y2, self.y1 = self.y1, y
        return y


def envelope(t: float, length: float, attack: float = 0.02, release: float = 0.07) -> float:
    if t < 0 or t > length:
        return 0.0
    return min(1.0, t / attack, (length - t) / release)


def voice(
    samples: list[float],
    start: float,
    length: float,
    f0a: float,
    f0b: float,
    va: str,
    vb: str,
    level: float,
    pitch: float,
) -> None:
    filters = [Resonator() for _ in range(3)]
    phase = 0.0
    rng = random.Random(7)
    n0, n = int(start * RATE), int(length * RATE)
    for i in range(n):
        t = i / RATE
        p = i / n
        f0 = (f0a + (f0b - f0a) * math.sin(p * math.pi / 2)) * pitch * (1 + 0.025 * math.sin(2 * math.pi * 6 * t))
        phase = (phase + f0 / RATE) % 1.0
        source = 2 * phase - 1  # sawtooth "glottal" buzz
        breath = (rng.random() * 2 - 1) * max(0.0, 1 - t / 0.05) * 0.8  # the "h"
        x = source * min(1.0, t / 0.03) + breath
        out = 0.0
        for k, flt in enumerate(filters):
            fa, ba, ga = VOWELS[va][k]
            fb, bb, gb = VOWELS[vb][k]
            out += flt(x, fa + (fb - fa) * p, ba + (bb - ba) * p) * (ga + (gb - ga) * p)
        samples[n0 + i] += out * envelope(t, length) * level


def plip(samples: list[float], start: float, fa: float, fb: float, level: float, pitch: float) -> None:
    n0, n = int(start * RATE), int(0.12 * RATE)
    phase = 0.0
    for i in range(n):
        t = i / RATE
        f = (fa + (fb - fa) * min(1.0, t / 0.05)) * pitch
        phase += 2 * math.pi * f / RATE
        samples[n0 + i] += math.sin(phase) * math.exp(-t / 0.035) * min(1.0, t / 0.002) * level


def synthesise(pitch: float = 1.0) -> list[float]:
    samples = [0.0] * int(1.0 * RATE)
    for syllable in SYLLABLES:
        voice(samples, *syllable, pitch=pitch)
    for p in PLIPS:
        plip(samples, *p, pitch=pitch)
    peak = max(abs(s) for s in samples) or 1.0
    return [s / peak * 0.7 for s in samples]  # about -3 dBFS


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--pitch", type=float, default=1.0, help="1.0 = default; 1.3 = squeakier gnome")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    data = synthesise(args.pitch)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(args.out), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(RATE)
        out.writeframes(b"".join(struct.pack("<h", int(s * 32767)) for s in data))
    print(f"wrote {args.out} ({len(data) / RATE:.2f} s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
