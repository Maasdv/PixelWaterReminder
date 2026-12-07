"""Pixel-art sprites stored as readable text grids.

A sprite file is JSON::

    {
      "name": "Bottle",
      "colors": {"cap": "#c4122f", "glass": "#8fc8ee"},
      "legend": {"R": "cap", "2": "glass"},
      "pixels": [
        ".RR.",
        "2222"
      ]
    }

* ``pixels``: one string per row; every row must be the same length.
* ``legend``: maps each character to a color name from ``colors``, or
  directly to a hex color like ``"#ff8800"``.
* ``.`` and space are transparent unless the legend says otherwise; a legend
  entry of ``null`` is also transparent.
* Color names make recolouring easy: settings.json ``appearance.palette``
  overrides them by name without touching the grid.

The same format drives the popup and the app icon (tools/make_assets.py).
"""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NamedTuple

from .config import ConfigError, parse_color

TRANSPARENT_CHARS = frozenset(". ")


class SpriteError(ValueError):
    pass


class Rect(NamedTuple):
    x: int
    y: int
    w: int
    h: int
    color: str


@dataclass(frozen=True)
class Sprite:
    name: str
    pixels: tuple[tuple[str | None, ...], ...]  # row-major hex colors, None = transparent

    @property
    def width(self) -> int:
        return len(self.pixels[0])

    @property
    def height(self) -> int:
        return len(self.pixels)

    def colors_used(self) -> set[str]:
        return {c for row in self.pixels for c in row if c}

    def rects(self) -> list[Rect]:
        """Cover the opaque pixels with few rectangles.

        Horizontal runs of one color are merged first, then identical runs on
        consecutive rows are stacked. Far fewer canvas items than one per pixel.
        """
        open_runs: dict[tuple[int, int, str], Rect] = {}
        done: list[Rect] = []
        for y, row in enumerate(self.pixels):
            current: dict[tuple[int, int, str], Rect] = {}
            for x, w, color in _row_runs(row):
                key = (x, w, color)
                above = open_runs.pop(key, None)
                current[key] = Rect(x, above.y, w, above.h + 1, color) if above else Rect(x, y, w, 1, color)
            done.extend(open_runs.values())
            open_runs = current
        done.extend(open_runs.values())
        return sorted(done, key=lambda r: (r.y, r.x))

    @classmethod
    def from_dict(cls, data: Any, palette: Mapping[str, str] | None = None) -> tuple[Sprite, list[str]]:
        """Build a sprite. Returns the sprite plus warnings about palette overrides."""
        if not isinstance(data, dict):
            raise SpriteError("a sprite file must contain a JSON object")
        rows = data.get("pixels")
        if not isinstance(rows, list) or not rows or not all(isinstance(r, str) for r in rows):
            raise SpriteError('"pixels" must be a non-empty list of strings')
        width = len(rows[0])
        if width == 0:
            raise SpriteError('"pixels" rows must not be empty')
        for y, row in enumerate(rows):
            if len(row) != width:
                raise SpriteError(f"row {y + 1} is {len(row)} characters wide, expected {width}")

        colors = _parse_color_table(data.get("colors", {}))
        warnings = []
        for name, value in (palette or {}).items():
            if name in colors:
                colors[name] = value
            else:
                warnings.append(
                    f"palette: sprite has no color named {name!r} (has: {', '.join(sorted(colors)) or 'none'})"
                )

        legend = data.get("legend", {})
        if not isinstance(legend, dict):
            raise SpriteError('"legend" must be an object like {"R": "cap"}')
        lookup: dict[str, str | None] = {c: None for c in TRANSPARENT_CHARS}
        for char, ref in legend.items():
            if len(char) != 1:
                raise SpriteError(f"legend key {char!r} must be a single character")
            lookup[char] = _resolve(ref, colors, char)

        grid = []
        for y, row in enumerate(rows):
            out_row = []
            for x, char in enumerate(row):
                if char not in lookup:
                    raise SpriteError(f"row {y + 1}, column {x + 1}: character {char!r} is not in the legend")
                out_row.append(lookup[char])
            grid.append(tuple(out_row))
        if not any(any(row) for row in grid):
            raise SpriteError("the sprite is completely transparent")
        return cls(str(data.get("name", "sprite")), tuple(grid)), warnings

    @classmethod
    def load(cls, path: Path, palette: Mapping[str, str] | None = None) -> tuple[Sprite, list[str]]:
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except OSError as exc:
            raise SpriteError(f"cannot read {path}: {exc}") from exc
        except json.JSONDecodeError as exc:
            raise SpriteError(f"{path.name} line {exc.lineno} column {exc.colno}: {exc.msg}") from exc
        try:
            return cls.from_dict(data, palette)
        except SpriteError as exc:
            raise SpriteError(f"{path.name}: {exc}") from exc


def _row_runs(row: tuple[str | None, ...]) -> Iterator[tuple[int, int, str]]:
    x = 0
    while x < len(row):
        color = row[x]
        start = x
        while x < len(row) and row[x] == color:
            x += 1
        if color:
            yield start, x - start, color


def _parse_color_table(raw: Any) -> dict[str, str]:
    if not isinstance(raw, dict):
        raise SpriteError('"colors" must be an object like {"cap": "#c4122f"}')
    try:
        return {str(name): parse_color(value) for name, value in raw.items()}
    except ConfigError as exc:
        raise SpriteError(f"colors: {exc}") from exc


def _resolve(ref: Any, colors: dict[str, str], char: str) -> str | None:
    if ref is None:
        return None
    if isinstance(ref, str) and ref in colors:
        return colors[ref]
    if isinstance(ref, str) and ref.startswith("#"):
        try:
            return parse_color(ref)
        except ConfigError as exc:
            raise SpriteError(f"legend {char!r}: {exc}") from exc
    raise SpriteError(f"legend {char!r} refers to {ref!r}, which is neither a color name nor a hex color")
