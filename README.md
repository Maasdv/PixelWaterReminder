# Pixel Water Reminder

A friendly little Windows app that reminds you to drink water. Every so often a
pixel-art water bottle slides in at the corner of your screen. Or, in
**gnome mode**, a gnome pops up in the middle of your screen, says something
and makes a sound. Or, in **disco mode**, the gnome and the bottle dance across
your whole screen under a disco ball, with a soft light show and a looping
beat. Click it and it goes away. Nothing runs between reminders.

Open the app to get the settings window: pick bottle, gnome or disco mode, how often,
sound and volume, quiet hours and days, size and position, and a preview button
to see it right away.

## Build it without a Windows PC (GitHub does it for you)

The project includes a GitHub Actions workflow that builds the Windows
installer on GitHub's own Windows machines. It's free for public repositories.

1. **Make a repository.** Sign in at github.com, click **New repository**, give
   it a name (e.g. `pixel-water-reminder`) and create it.
2. **Upload the project.** The easiest way is [GitHub Desktop](https://desktop.github.com):
   *Add* the unzipped `PixelWaterReminder` folder as a repository, publish it,
   and push. If you upload through the website instead, make sure the hidden
   `.github` folder comes along (on a Mac, press Cmd+Shift+. in Finder to see it).
3. **Wait for the build.** Open the **Actions** tab. A "Build" run starts
   automatically and takes about 5 minutes. A green tick means it worked.
4. **Download the installer.** Click the run, scroll to **Artifacts** and
   download `PixelWaterReminder-Setup` (a zip holding `PixelWaterReminder_Setup.exe`).

**To share it with friends**, make a release: on the repository page click
**Releases → Draft a new release**, type a new tag like `v1.2.0`, and
**Publish**. The workflow builds again and attaches `PixelWaterReminder_Setup.exe`
to the release. Send your friends that release link.

What your friends will see: the installer isn't code-signed (that costs money),
so Windows may show *"Windows protected your PC"*. They click **More info →
Run anyway**. After installing, the settings window opens so they can pick
bottle or gnome mode. *Pixel Water Reminder* in the Start menu opens it again
later.

If a build fails, click the red run in the Actions tab. The log shows which step
broke (tests, icon, PyInstaller or installer).

## Try it on your own Mac or Linux computer

The settings window and the popups also run on macOS and Linux, which is handy
for trying changes before you build. Scheduling and sound are Windows-only.

```bash
cd PixelWaterReminder
python3 -m pip install -e .
python3 -m pixel_water_reminder            # the settings window ("Show me a preview" works)
python3 -m pixel_water_reminder --test     # one reminder right now
```

On Linux the popup shows on a dark box instead of a see-through background.
That's only a Linux limitation; on Windows only the art is visible.

## Build on Windows (optional)

With Python 3.10+ and [Inno Setup 6](https://jrsoftware.org/isdl.php) installed:
`.\build.ps1` → `dist\PixelWaterReminder_Setup.exe`. Switches: `-Icon <file>`,
`-SkipTests`, `-SkipInstaller`, `-Python python`.

## Changing the icon

The icon is embedded in the app, the installer, the Start menu and the
uninstaller. The build picks the first of these it finds in `assets/`:

1. `assets/icon.ico`: a finished Windows icon, used as-is
2. `assets/icon.png`: any picture; small pixel art stays crisp, big images are scaled smoothly
3. `assets/icon.json`: the default pixel bottle, as an editable text grid (16×16 works best)

So to change it: drop an `icon.png` (or `.ico`) into `assets/` and push, and
GitHub builds with it. To return to the 1.0 water drop, copy
`examples/sprites/droplet.json` over `assets/icon.json`.

Preview on any computer: `python3 tools/make_assets.py --preview`, then open
`build/assets/preview.png` (every size, on light and dark backgrounds).

Windows caches icons. If an old icon sticks around after upgrading, run
`ie4uinit.exe -show` or sign out and back in.

## All settings (advanced)

The settings window covers the everyday options. Everything is stored in
`%LOCALAPPDATA%\PixelWaterReminder\settings.json`, which also has extra options
for tinkerers (animations, colours, custom pictures). Open it from the window's
**Advanced...** link. The window keeps any options it doesn't show. After
editing `interval_minutes` by hand, re-save in the window (or run
`register_task.ps1`) to update the schedule.

| Key | Default | Meaning |
| --- | --- | --- |
| `mode` | `"bottle"` | `"gnome"`: gnome mode (middle of the screen, speech bubble, own sound). `"disco"`: both dance across the screen |
| `enabled` | `true` | `false` pauses all reminders (the task keeps running but exits at once) |
| `sound` | `true` | Play a sound when the popup appears |
| `volume` | `70` | 0–100, perceptual curve |
| `interval_minutes` | `60` | Minutes between reminders, 1–1440 |
| `sound_file` | `null` | Your own `.wav` for the bottle; `null` = built-in chime (the gnome always uses his own sound) |
| `log_level` | `"info"` | `debug`, `info`, `warning` or `error` |
| `popup.position` | `"bottom-right"` | Bottle: `bottom-right`, `bottom-left`, `top-right`, `top-left`, `center` |
| `popup.margin` | `40` | Pixels between the art and the screen edge |
| `popup.auto_dismiss_seconds` | `10` | Go away by itself after this many seconds (clicking still closes it sooner); the window offers 3 s – 1.5 min, `0` here = wait for a click |
| `animation.slide_from` | `"auto"` | Bottle: `auto` (nearest side edge), `left`, `right`, `top`, `bottom`, `pop` (grow), `none` (just appear) |
| `animation.slide_in_ms` / `slide_out_ms` | `700` / `450` | Animation durations |
| `animation.easing_in` / `easing_out` | `"cubic_out"` / `"cubic_in"` | `linear`, `quad_in`, `quad_out`, `cubic_in`, `cubic_out`, `cubic_in_out`, `back_out`, `bounce_out` |
| `animation.fps` | `30` | Frames per second while moving |
| `appearance.sprite` | `null` | Path to your own sprite file; `null` = built-in bottle |
| `appearance.size` | `"medium"` | Bottle size: `small`, `medium`, `large`, `huge` |
| `appearance.scale` | `"auto"` | Exact screen pixels per art pixel; `auto` = from `size` and display scaling |
| `appearance.palette` | `{}` | Recolour by name, e.g. `{"cap": "#1f9d55"}` |
| `schedule.quiet_hours` | `null` | e.g. `{"start": "18:00", "end": "08:30"}`; overnight ranges work |
| `schedule.days` | all days | `"weekdays"`, `"weekends"`, `"all"` or a list like `["mon", "wed"]` |
| `gnome.message` | `"Time for a sip of water!"` | What the gnome says (max 80 characters; empty = no speech bubble) |
| `gnome.size` | `"medium"` | `small`, `medium`, `large`, `huge` |
| `gnome.hop` | `true` | Hop around while waiting to be clicked |
| `disco.lights` | `true` | Disco: soft coloured light show over the whole screen (slow colour changes, no strobe; click-through) |

Notes:

* Paths may use `%VARIABLES%` and `~`; relative paths are relative to the folder holding settings.json.
* Keys starting with `_` are ignored, so `"_note": "..."` works as a comment.
* A typo or invalid value never breaks the popup: that one setting falls back to its default, and **Check settings** tells you what is wrong (including "did you mean…?" for misspelled keys).
* A different settings file: `PixelWaterReminder.exe --config D:\my.json`, or set `PIXELWATER_CONFIG`.

See `examples/settings.example.json` for a customised file.

## Custom sprites

Sprites are plain-text pixel grids, so you can draw in any editor:

```json
{
  "name": "Tiny cup",
  "colors": { "rim": "#4774b4", "water": "#8fd3df" },
  "legend": { "R": "rim", "w": "water" },
  "pixels": [
    "R....R",
    "RwwwwR",
    ".RRRR."
  ]
}
```

* Every row must have the same length. `.` and space are transparent.
* A legend entry can be a color name from `colors`, a hex color directly, or `null`.
* Preview without changing settings: `PixelWaterReminder.exe --sprite path\to\sprite.json`.
* The built-in bottle is `src/pixel_water_reminder/assets/sprites/bottle.json`; its color names (`cap`, `cap_dark`, `aqua`, …) are what `appearance.palette` overrides.

## Command line

```text
PixelWaterReminder.exe                  open the settings window
PixelWaterReminder.exe --remind         show a reminder if due (what Task Scheduler runs)
PixelWaterReminder.exe --test           show one now, ignoring "enabled" and the schedule
PixelWaterReminder.exe --sprite F.json  preview a sprite
PixelWaterReminder.exe --init-config    create settings.json / add missing options
PixelWaterReminder.exe --open-config    open settings.json in your editor
PixelWaterReminder.exe --check-config   validate settings, sprite and sound
PixelWaterReminder.exe --quiet          with the above: no message box
```

`register_task.ps1` (installed next to the exe) accepts `-Minutes 45`,
`-Unregister` and `-WhatIf`.

Log file: `%LOCALAPPDATA%\PixelWaterReminder\reminder.log` (rotates at 256 KB).

## Development

```powershell
python -m venv .venv; .venv\Scripts\activate
pip install -e ".[dev]"
pytest                                   # 100 tests; run on Linux/macOS too
ruff check . ; ruff format --check .
python -m pixel_water_reminder           # settings window, from source
python -m pixel_water_reminder --test    # a reminder, from source
```

```
src/pixel_water_reminder/
  app.py            command line, guards (enabled / schedule / single instance), logging
  settings_ui.py    the settings window (what opens when you start the app)
  settings_model.py what the window edits, without UI code (tested)
  scheduler.py      creates/updates the Windows scheduled task
  themes.py         turns settings into a popup plan per mode (bottle, gnome)
  config.py         settings schema, validation, settings.json read/write
  popup.py          the popup window: slide/pop in, hop, speech bubble, out
  disco.py          disco mode: light show layer + stage with disco ball and dancers
  dance.py          disco choreography as pure maths (add your own moves here)
  layout.py    where the popup rests and slides from (pure, testable)
  sprite.py         text-grid sprite format and rectangle merging
  sound.py          WAV loading, volume, playback
  easing.py         animation curves (add your own here)
  winapi.py         typed Win32 calls (work area, tool window, DPI, mutex)
  paths.py          file locations
  assets/           bottle + gnome sprites and sounds (bundled into the exe)
assets/icon.json          the app icon as an editable sprite
tools/make_assets.py      icon (.ico) + installer images from a sprite or image
tools/make_disco_mix.py   re-mixes disco.wav from gnome.wav + notify.wav on a 120 BPM beat
tools/make_gnome_sound.py synthesises an alternative gnome voice (the shipped gnome.wav is a recording)
.github/workflows/        builds the Windows installer on GitHub
packaging/                PyInstaller spec, Inno Setup script, register_task.ps1
examples/                 example settings and the 1.0 drop as a sprite
```

To add a setting: add one `option(...)` line in `config.py` (default, validator)
and read it where you need it. Validation, `--init-config`, "did you mean"
hints and the round-trip test pick it up automatically.
