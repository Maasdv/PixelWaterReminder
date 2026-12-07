import json
from pathlib import Path

import pytest

from pixel_water_reminder import paths
from pixel_water_reminder.sprite import Sprite, SpriteError

ROOT = Path(__file__).parent.parent
V1 = json.loads((Path(__file__).parent / "data" / "bottle_v1.json").read_text())


def paint_rects(rects, width, height):
    grid = [[None] * width for _ in range(height)]
    for x, y, w, h, color in rects:
        for yy in range(y, y + h):
            for xx in range(x, x + w):
                grid[yy][xx] = color
    return [tuple(row) for row in grid]


def test_bundled_bottle_is_pixel_identical_to_version_1_0():
    sprite, warnings = Sprite.load(paths.DEFAULT_SPRITE)
    assert warnings == []
    v1_rects = [(x, y, w, h, V1["colors"][name]) for x, y, w, h, name in V1["rects"]]
    assert (sprite.width, sprite.height) == (12, 34)
    assert list(sprite.pixels) == paint_rects(v1_rects, 12, 34)


@pytest.mark.parametrize(
    "path",
    [
        paths.DEFAULT_SPRITE,
        paths.GNOME_SPRITE,
        ROOT / "assets" / "icon.json",
        ROOT / "examples" / "sprites" / "droplet.json",
    ],
)
def test_rect_merging_covers_exactly_the_opaque_pixels(path):
    sprite, _ = Sprite.load(path)
    rects = sprite.rects()
    assert paint_rects(rects, sprite.width, sprite.height) == list(sprite.pixels)
    opaque = sum(1 for row in sprite.pixels for c in row if c)
    assert len(rects) < opaque  # merging actually reduces the item count


def test_palette_override_by_name():
    sprite, warnings = Sprite.load(paths.DEFAULT_SPRITE, {"cap": "#00ff00", "nonsense": "#000000"})
    assert sprite.pixels[0][4] == "#00ff00"
    assert len(warnings) == 1 and "nonsense" in warnings[0]


def test_direct_hex_and_null_in_legend():
    sprite, _ = Sprite.from_dict({"legend": {"x": "#abc", "o": None}, "pixels": ["xo", "ox"]})
    assert sprite.pixels == (("#aabbcc", None), (None, "#aabbcc"))


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ({"pixels": ["ab", "a"], "legend": {"a": "#000", "b": "#000"}}, "row 2"),
        ({"pixels": ["az"], "legend": {"a": "#000"}}, "'z' is not in the legend"),
        ({"pixels": ["a"], "legend": {"a": "nocolor"}}, "neither a color name"),
        ({"pixels": ["..."]}, "completely transparent"),
        ({"pixels": []}, "non-empty"),
        ({"pixels": ["a"], "legend": {"ab": "#000"}}, "single character"),
    ],
)
def test_helpful_errors(data, message):
    with pytest.raises(SpriteError, match=message):
        Sprite.from_dict(data)


def test_load_reports_file_name_and_json_position(tmp_path):
    bad = tmp_path / "mine.json"
    bad.write_text('{"pixels": [\n"a",\n]}', encoding="utf-8")
    with pytest.raises(SpriteError, match=r"mine\.json line \d+ column \d+"):
        Sprite.load(bad)
