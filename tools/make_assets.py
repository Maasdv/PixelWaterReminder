"""Generate the app icon and installer images from editable sources.

    python tools/make_assets.py                      # assets/icon.ico, icon.png or icon.json
    python tools/make_assets.py --icon my_icon.png   # any image (pixel art or not)
    python tools/make_assets.py --icon my_icon.ico   # use a ready-made .ico as-is
    python tools/make_assets.py --preview            # also write a preview sheet

Outputs (in build/assets/, picked up by the PyInstaller spec and installer):
    app.ico                       exe, shortcuts, Start menu, setup.exe, uninstaller
    wizard-small.bmp / @2x        small image at the top of the installer pages
    wizard-large.bmp / @2x        tall image on the installer's welcome/finish pages
    preview.png                   (with --preview) every size side by side

Pixel art stays crisp: sprites and small images are scaled by whole numbers
with nearest-neighbour sampling, never blurred. Requires Pillow (dev dependency).
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from pixel_water_reminder.sprite import Sprite  # noqa: E402

ICON_SIZES = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)  # Windows picks per DPI/view
PIXEL_ART_MAX = 64  # images up to this size are treated as pixel art
WIZARD_SMALL = (55, 55)
WIZARD_LARGE = (164, 314)


def sprite_image(sprite: Sprite) -> Image.Image:
    img = Image.new("RGBA", (sprite.width, sprite.height), (0, 0, 0, 0))
    for y, row in enumerate(sprite.pixels):
        for x, color in enumerate(row):
            if color:
                img.putpixel((x, y), _rgba(color))
    return img


def load_source(path: Path) -> Image.Image:
    if path.suffix.lower() == ".json":
        sprite, warnings = Sprite.load(path)
        for warning in warnings:
            print("warning:", warning)
        return sprite_image(sprite)
    return Image.open(path).convert("RGBA")


def fit(img: Image.Image, size: tuple[int, int], pad: int = 0) -> Image.Image:
    """Scale ``img`` to fit ``size`` (minus padding), centred on transparency."""
    box_w, box_h = size[0] - 2 * pad, size[1] - 2 * pad
    if max(img.size) <= PIXEL_ART_MAX:
        factor = min(box_w // img.width, box_h // img.height)
        if factor >= 1:
            scaled = img.resize((img.width * factor, img.height * factor), Image.NEAREST)
        else:  # smaller than the art itself: no clean way to stay pixel-perfect
            scaled = img.copy()
            scaled.thumbnail((box_w, box_h), Image.LANCZOS)
    else:
        scaled = img.copy()
        scaled.thumbnail((box_w, box_h), Image.LANCZOS)
    canvas = Image.new("RGBA", size, (0, 0, 0, 0))
    canvas.alpha_composite(scaled, ((size[0] - scaled.width) // 2, (size[1] - scaled.height) // 2))
    return canvas


def make_icon(source: Path, out: Path) -> list[Image.Image]:
    if source.suffix.lower() == ".ico":
        shutil.copyfile(source, out)
        return [Image.open(source).convert("RGBA")]
    art = load_source(source)
    frames = [fit(art, (s, s)) for s in ICON_SIZES]
    frames[-1].save(out, format="ICO", sizes=[f.size for f in frames], append_images=frames[:-1], bitmap_format="bmp")
    return frames


def wizard_background(size: tuple[int, int], top: str, bottom: str) -> Image.Image:
    img = Image.new("RGBA", size)
    draw = ImageDraw.Draw(img)
    (r1, g1, b1, _), (r2, g2, b2, _) = _rgba(top), _rgba(bottom)
    for y in range(size[1]):
        t = y / max(1, size[1] - 1)
        draw.line(
            [(0, y), (size[0], y)],
            fill=(round(r1 + (r2 - r1) * t), round(g1 + (g2 - g1) * t), round(b1 + (b2 - b1) * t), 255),
        )
    return img


def make_wizard_images(icon_art: Image.Image, popup_art: Image.Image, out_dir: Path, top: str, bottom: str) -> None:
    for scale, suffix in ((1, ""), (2, "@2x")):
        small = fit(icon_art, (WIZARD_SMALL[0] * scale, WIZARD_SMALL[1] * scale), pad=4 * scale)
        _save_bmp(small, out_dir / f"wizard-small{suffix}.bmp", "#ffffff")

        size = (WIZARD_LARGE[0] * scale, WIZARD_LARGE[1] * scale)
        large = wizard_background(size, top, bottom)
        large.alpha_composite(fit(popup_art, size, pad=30 * scale))
        large.convert("RGB").save(out_dir / f"wizard-large{suffix}.bmp")


def _save_bmp(img: Image.Image, path: Path, background: str) -> None:
    """Inno Setup wants 24-bit BMPs: flatten transparency onto ``background``."""
    flat = Image.new("RGBA", img.size, _rgba(background))
    flat.alpha_composite(img)
    flat.convert("RGB").save(path)


def make_preview(frames: list[Image.Image], out: Path) -> None:
    width = sum(f.width for f in frames) + 10 * (len(frames) + 1)
    height = max(f.height for f in frames) + 20
    sheet = Image.new("RGBA", (width, height * 2), (255, 255, 255, 255))
    ImageDraw.Draw(sheet).rectangle([0, height, width, height * 2], fill=(32, 32, 32, 255))  # dark-mode row
    x = 10
    for frame in frames:
        for row in (0, 1):
            sheet.alpha_composite(frame, (x, row * height + 10))
        x += frame.width + 10
    sheet.save(out)


def _rgba(hex_color: str) -> tuple[int, int, int, int]:
    value = hex_color.lstrip("#")
    return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16), 255


def default_icon() -> Path:
    """assets/icon.ico or icon.png wins over assets/icon.json, so swapping the
    icon is just dropping a file into assets/ (handy when building on GitHub)."""
    for name in ("icon.ico", "icon.png", "icon.json"):
        if (ROOT / "assets" / name).exists():
            return ROOT / "assets" / name
    raise SystemExit("no icon found in assets/")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--icon", type=Path, default=ROOT / "assets" / "icon.json", help="sprite .json, image file or .ico"
    )
    parser.add_argument(
        "--popup-sprite",
        type=Path,
        default=ROOT / "src" / "pixel_water_reminder" / "assets" / "sprites" / "bottle.json",
        help="art for the large installer image",
    )
    parser.add_argument(
        "--wizard-colors",
        nargs=2,
        metavar=("TOP", "BOTTOM"),
        default=("#eaf6ff", "#bfe3f7"),
        help="installer image gradient",
    )
    parser.add_argument("--out", type=Path, default=ROOT / "build" / "assets")
    parser.add_argument("--preview", action="store_true")
    args = parser.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    frames = make_icon(args.icon, args.out / "app.ico")
    icon_art = frames[-1] if args.icon.suffix.lower() == ".ico" else load_source(args.icon)
    make_wizard_images(icon_art, load_source(args.popup_sprite), args.out, *args.wizard_colors)
    if args.preview:
        make_preview(frames, args.out / "preview.png")
    print(f"assets written to {args.out}")
    print(json.dumps(sorted(p.name for p in args.out.iterdir())))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
