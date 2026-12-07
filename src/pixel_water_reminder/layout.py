"""Popup geometry: where it rests and where it comes in from. No Tk needed."""

from __future__ import annotations

from dataclasses import dataclass

from .winapi import Rect


@dataclass(frozen=True)
class Point:
    x: int
    y: int


@dataclass(frozen=True)
class Layout:
    """Where the popup window starts (off-screen) and where it comes to rest."""

    width: int
    height: int
    rest: Point
    hidden: Point

    @classmethod
    def compute(cls, area: Rect, width: int, height: int, position: str, margin: int, entrance: str) -> Layout:
        if position == "center":
            rest = Point(
                area.left + (area.right - area.left - width) // 2, area.top + (area.bottom - area.top - height) // 2
            )
            nearest = "bottom"
        else:
            vertical, horizontal = position.split("-")  # e.g. "bottom", "right"
            rest_x = area.right - width - margin if horizontal == "right" else area.left + margin
            rest_y = area.bottom - height - margin if vertical == "bottom" else area.top + margin
            rest = Point(rest_x, rest_y)
            nearest = horizontal

        side = nearest if entrance == "auto" else entrance
        hidden = {
            "right": Point(area.right, rest.y),
            "left": Point(area.left - width, rest.y),
            "bottom": Point(rest.x, area.bottom),
            "top": Point(rest.x, area.top - height),
        }.get(side, rest)  # "none" and "pop" do not move the window
        return cls(width, height, rest, hidden)
