# PyInstaller spec. Normally run through build.ps1; by hand:
#     pyinstaller packaging/PixelWaterReminder.spec --distpath dist --workpath build/pyinstaller
#
# The icon comes from build/assets/app.ico (made by tools/make_assets.py).
# To use a different icon: change assets/icon.json, or run
#     .\build.ps1 -Icon path\to\icon.png
# The icon is embedded in the .exe at build time, so you need to rebuild.

from pathlib import Path

ROOT = Path(SPECPATH).parent  # noqa: F821 - SPECPATH is provided by PyInstaller
SRC = ROOT / "src"
ICON = ROOT / "build" / "assets" / "app.ico"
if not ICON.exists():
    raise SystemExit(f"{ICON} is missing. Run: python tools/make_assets.py")

a = Analysis(  # noqa: F821
    [str(SRC / "pixel_water_reminder" / "__main__.py")],
    pathex=[str(SRC)],
    datas=[(str(SRC / "pixel_water_reminder" / "assets"), "pixel_water_reminder/assets")],
    # Parts of the standard library this app never uses. Leaving them out
    # roughly halves the install size (OpenSSL alone is ~7.5 MB). If a future
    # feature needs one of them, remove it from this list.
    excludes=[
        "ssl", "_ssl", "_hashlib", "_decimal", "decimal", "_lzma", "lzma", "_bz2", "bz2",
        "unittest", "pydoc", "doctest", "pdb", "tkinter.test", "test",
    ],
    noarchive=False,
)
pyz = PYZ(a.pure)  # noqa: F821

exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="PixelWaterReminder",
    icon=str(ICON),
    console=False,  # windowed: no console flashes up every reminder
    upx=False,  # UPX-packed exes trigger antivirus false positives
)

coll = COLLECT(  # noqa: F821
    exe,
    a.binaries,
    a.datas,
    name="PixelWaterReminder",
)
