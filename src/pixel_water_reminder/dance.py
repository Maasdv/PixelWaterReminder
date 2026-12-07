"""Disco choreography: pure maths, no windows (so it can be tested and tweaked).

Every 8 beats the dancers switch to another move, blending smoothly so nobody
teleports. On top of the path each dancer has a personal style:

* the bottle spins around its own axis (it gets thin, flips, and comes back)
* the gnome hops on every beat, squashes and stretches, and turns left/right

Positions are normalised: (0, 0) is the top-left of the dance floor and (1, 1)
the bottom-right. The disco window maps them to screen pixels.

To add a move, write ``def my_move(t, k) -> (u, v)`` and add it to ``MOVES``.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

BPM = 120
BEAT = 60 / BPM  # seconds per beat (matches disco.wav)
MOVE_BEATS = 8  # beats per move
BLEND = 2.0  # seconds to glide from one move into the next

Move = Callable[[float, int], tuple[float, float]]  # (time s, dancer index) -> (u, v)
TAU = 2 * math.pi


def _tri(x: float) -> float:
    """Triangle wave 0..1..0 with period 1."""
    return 1 - abs(2 * (x % 1.0) - 1)


def figure_eight(t: float, k: int) -> tuple[float, float]:
    w = TAU / (4 * BEAT * 2)
    phase = math.pi * k
    return 0.5 + 0.38 * math.sin(w * t + phase), 0.5 + 0.3 * math.sin(2 * (w * t + phase))


def orbit(t: float, k: int) -> tuple[float, float]:
    angle = TAU * t / (8 * BEAT) + math.pi * k  # opposite each other
    return 0.5 + 0.33 * math.cos(angle), 0.5 + 0.33 * math.sin(angle)


def bounce(t: float, k: int) -> tuple[float, float]:
    """Screensaver-style bouncing off the edges."""
    return _tri(t * 0.23 + k * 0.37), _tri(t * 0.31 + k * 0.61)


def zigzag(t: float, k: int) -> tuple[float, float]:
    return _tri(t / (8 * BEAT) + k * 0.5), 0.2 + 0.6 * _tri(t / (2 * BEAT) + k * 0.5)


def spiral(t: float, k: int) -> tuple[float, float]:
    radius = 0.08 + 0.3 * _tri(t / (8 * BEAT))
    angle = TAU * t / (4 * BEAT) + math.pi * k  # one turn per bar
    return 0.5 + radius * math.cos(angle), 0.5 + radius * math.sin(angle)


def conga(t: float, k: int) -> tuple[float, float]:
    """Both on the same path, the second dancer one beat behind."""
    return figure_eight(t - k * 2 * BEAT, 0)


MOVES: dict[str, Move] = {
    "figure_eight": figure_eight,
    "orbit": orbit,
    "bounce": bounce,
    "zigzag": zigzag,
    "spiral": spiral,
    "conga": conga,
}


@dataclass(frozen=True)
class Pose:
    u: float  # 0..1 across the floor
    v: float  # 0..1 down the floor
    scale_x: float  # negative = mirrored
    scale_y: float
    lift: float  # 0..1 of a hop (multiply by the hop height)


class Choreography:
    def __init__(self, order: list[str]) -> None:
        unknown = set(order) - set(MOVES)
        if unknown or not order:
            raise ValueError(f"unknown moves: {sorted(unknown)}")
        self.order = order

    def move_at(self, t: float) -> int:
        return int(t // (MOVE_BEATS * BEAT)) % len(self.order)

    def position(self, t: float, k: int) -> tuple[float, float]:
        index = self.move_at(t)
        current = MOVES[self.order[index]](t, k)
        since_switch = t % (MOVE_BEATS * BEAT)
        if t < MOVE_BEATS * BEAT or since_switch >= BLEND:
            return current
        previous = MOVES[self.order[index - 1]](t, k)
        e = _smoothstep(since_switch / BLEND)
        return previous[0] + (current[0] - previous[0]) * e, previous[1] + (current[1] - previous[1]) * e

    def pose(self, t: float, k: int, style: str) -> Pose:
        u, v = self.position(t, k)
        beat = t / BEAT
        if style == "bottle":  # spin around its own axis, bob gently
            return Pose(u, v, math.cos(TAU * beat / 2), 1.0, 0.35 * abs(math.sin(math.pi * beat)))
        # gnome: hop every beat, squash on landing, face the other way every 2 beats
        squash = 1 + 0.14 * math.cos(TAU * beat)
        facing = 1 if int(beat // 2) % 2 == 0 else -1
        return Pose(u, v, facing / math.sqrt(squash), squash, abs(math.sin(math.pi * beat)))


def _smoothstep(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)
