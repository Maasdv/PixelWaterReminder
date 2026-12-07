"""Easing curves for the slide animation.

Every function maps progress ``p`` in [0, 1] to an eased value, with
``f(0) == 0`` and ``f(1) == 1``. Values may overshoot in between (``back_out``).
To add a curve, write a function and register it in ``EASINGS``; it is then
immediately usable from settings.json.
"""

from __future__ import annotations

from collections.abc import Callable

Easing = Callable[[float], float]


def linear(p: float) -> float:
    return p


def quad_in(p: float) -> float:
    return p * p


def quad_out(p: float) -> float:
    return 1 - (1 - p) ** 2


def cubic_in(p: float) -> float:
    return p**3


def cubic_out(p: float) -> float:
    return 1 - (1 - p) ** 3


def cubic_in_out(p: float) -> float:
    return 4 * p**3 if p < 0.5 else 1 - (-2 * p + 2) ** 3 / 2


def back_out(p: float, overshoot: float = 1.70158) -> float:
    c3 = overshoot + 1
    return 1 + c3 * (p - 1) ** 3 + overshoot * (p - 1) ** 2


def bounce_out(p: float) -> float:
    n, d = 7.5625, 2.75
    if p < 1 / d:
        return n * p * p
    if p < 2 / d:
        p -= 1.5 / d
        return n * p * p + 0.75
    if p < 2.5 / d:
        p -= 2.25 / d
        return n * p * p + 0.9375
    p -= 2.625 / d
    return n * p * p + 0.984375


EASINGS: dict[str, Easing] = {
    "linear": linear,
    "quad_in": quad_in,
    "quad_out": quad_out,
    "cubic_in": cubic_in,
    "cubic_out": cubic_out,
    "cubic_in_out": cubic_in_out,
    "back_out": back_out,
    "bounce_out": bounce_out,
}
