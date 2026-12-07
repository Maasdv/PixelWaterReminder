"""The settings window: what people see when they open the app.

Layout::

    +--------------------------------------------------+
    | [art]  Pixel Water Reminder        [x] Reminders on
    |        <what this mode does>                      |   header, coloured per mode
    +--------------------------------------------------+
    |  ( Water bottle )   ( Gnome mode )                |   big mode cards
    |  [ Reminder | Sound | Quiet times ]               |   tabs
    |  ...                                              |
    |  [Show me a preview]          [Save]  [Close]     |
    |  status line                                      |
    +--------------------------------------------------+

All value logic lives in settings_model.py; this file only builds widgets.
"""

from __future__ import annotations

import json
import logging
import subprocess
import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import APP_NAME, DISPLAY_NAME, __version__, paths, scheduler, sound, themes, winapi
from .config import DAY_NAMES, load_settings, write_json_atomic
from .settings_model import (
    AUTO_HIDE_LABELS,
    DAY_LABELS,
    MODE_INFO,
    POSITION_LABELS,
    SIZE_LABELS,
    TIME_CHOICES,
    Form,
    apply_form,
    form_from_settings,
    validate_form,
)
from .sprite import Sprite

log = logging.getLogger(__name__)

THEME = {  # header background, accent colour
    "bottle": ("#e4f3fc", "#3f7bc0"),
    "gnome": ("#e6f2e4", "#c4122f"),
    "disco": ("#efe4fb", "#7b2cbf"),
}
HEADER_TITLES = {"bottle": DISPLAY_NAME, "gnome": "Gnome Mode", "disco": "Disco Mode"}
WINDOW_TITLES = {mode: f"{DISPLAY_NAME} - {MODE_INFO[mode][0]}" for mode in MODE_INFO}


def run_settings_window(config_path: Path) -> int:
    with winapi.SingleInstance(f"{APP_NAME}.Settings") as instance:
        if not instance.acquired:
            winapi.focus_window(*WINDOW_TITLES.values())
            return 0
        winapi.enable_dpi_awareness()
        SettingsWindow(config_path).run()
    return 0


class SettingsWindow:
    def __init__(self, config_path: Path) -> None:
        self.config_path = config_path
        self.root = tk.Tk()
        self.root.report_callback_exception = self._report_error
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.minsize(520, 0)
        self.dpi = winapi.system_dpi() / 96
        self.sprites = {
            "bottle": Sprite.load(paths.DEFAULT_SPRITE)[0],
            "gnome": Sprite.load(paths.GNOME_SPRITE)[0],
            "disco": Sprite.load(paths.DISCO_BALL_SPRITE)[0],
        }
        self._images: dict[str, tk.PhotoImage] = {}  # keep references or Tk drops them
        self.sound_file: str | None = None

        self._load()
        self._build()
        self._show_form(self.saved_form)
        self._on_mode_change()
        self._center()

    def run(self) -> None:
        self.root.mainloop()

    # -- data -----------------------------------------------------------------

    def _load(self) -> None:
        loaded = load_settings(self.config_path)
        self.raw: dict = {}
        if loaded.exists:
            try:
                raw = json.loads(self.config_path.read_text(encoding="utf-8-sig"))
                self.raw = raw if isinstance(raw, dict) else {}
            except (OSError, json.JSONDecodeError):
                self.raw = {}
        self.base_dir = loaded.base_dir
        self.saved_form = form_from_settings(loaded.settings)
        self.load_warnings = loaded.warnings

    def _read_form(self) -> Form:
        v = self.vars
        try:
            interval = int(v["interval"].get())
        except (ValueError, tk.TclError):
            interval = 0
        return Form(
            enabled=v["enabled"].get(),
            mode=v["mode"].get(),
            interval_minutes=interval,
            sound=v["sound"].get(),
            volume=round(v["volume"].get()),
            sound_file=self.sound_file,
            auto_dismiss_seconds=_key_for(AUTO_HIDE_LABELS, v["auto_hide"].get(), 0),
            position=_key_for(POSITION_LABELS, v["position"].get(), "bottom-right"),
            bottle_size=_key_for(SIZE_LABELS, v["bottle_size"].get(), "medium"),
            gnome_message=v["gnome_message"].get().strip(),
            gnome_size=_key_for(SIZE_LABELS, v["gnome_size"].get(), "medium"),
            gnome_hop=v["gnome_hop"].get(),
            disco_lights=v["disco_lights"].get(),
            quiet_enabled=v["quiet"].get(),
            quiet_start=v["quiet_start"].get().strip(),
            quiet_end=v["quiet_end"].get().strip(),
            days={d for d in DAY_NAMES if v[f"day_{d}"].get()},
        )

    def _show_form(self, form: Form) -> None:
        v = self.vars
        v["enabled"].set(form.enabled)
        v["mode"].set(form.mode)
        v["interval"].set(str(form.interval_minutes))
        v["sound"].set(form.sound)
        v["volume"].set(form.volume)
        self.sound_file = form.sound_file
        auto = form.auto_dismiss_seconds
        if auto not in AUTO_HIDE_LABELS:  # a custom value typed into settings.json
            AUTO_HIDE_LABELS[auto] = f"After {auto:g} seconds"
            self.auto_hide_box.config(values=list(AUTO_HIDE_LABELS.values()))
        v["auto_hide"].set(AUTO_HIDE_LABELS[auto])
        v["position"].set(POSITION_LABELS[form.position])
        v["bottle_size"].set(SIZE_LABELS[form.bottle_size])
        v["gnome_message"].set(form.gnome_message)
        v["gnome_size"].set(SIZE_LABELS[form.gnome_size])
        v["gnome_hop"].set(form.gnome_hop)
        v["disco_lights"].set(form.disco_lights)
        v["quiet"].set(form.quiet_enabled)
        v["quiet_start"].set(form.quiet_start)
        v["quiet_end"].set(form.quiet_end)
        for day in DAY_NAMES:
            v[f"day_{day}"].set(day in form.days)
        self._update_sound_label()
        self._update_quiet_state()

    # -- layout ---------------------------------------------------------------

    def _build(self) -> None:
        self.vars: dict[str, tk.Variable] = {
            "enabled": tk.BooleanVar(),
            "mode": tk.StringVar(),
            "interval": tk.StringVar(),
            "sound": tk.BooleanVar(),
            "volume": tk.DoubleVar(),  # ttk.Scale writes floats
            "auto_hide": tk.StringVar(),
            "position": tk.StringVar(),
            "bottle_size": tk.StringVar(),
            "gnome_message": tk.StringVar(),
            "gnome_size": tk.StringVar(),
            "gnome_hop": tk.BooleanVar(),
            "disco_lights": tk.BooleanVar(),
            "quiet": tk.BooleanVar(),
            "quiet_start": tk.StringVar(),
            "quiet_end": tk.StringVar(),
            **{f"day_{d}": tk.BooleanVar() for d in DAY_NAMES},
        }
        style = ttk.Style(self.root)
        style.configure("Card.TRadiobutton", padding=8)
        style.configure("Status.TLabel", foreground="#4a5560")

        self._build_header()
        body = ttk.Frame(self.root, padding=(16, 12, 16, 8))
        body.pack(fill="both", expand=True)
        self._build_mode_cards(body)
        notebook = ttk.Notebook(body)
        notebook.pack(fill="both", expand=True, pady=(12, 0))
        notebook.add(self._build_reminder_tab(notebook), text="  Reminder  ")
        notebook.add(self._build_sound_tab(notebook), text="  Sound  ")
        notebook.add(self._build_schedule_tab(notebook), text="  Quiet times  ")
        self._build_footer()

        self.vars["mode"].trace_add("write", lambda *_: self._on_mode_change())
        self.vars["volume"].trace_add(
            "write", lambda *_: self.volume_label.config(text=f"{round(self.vars['volume'].get())} %")
        )
        self.vars["quiet"].trace_add("write", lambda *_: self._update_quiet_state())
        self.vars["sound"].trace_add("write", lambda *_: self._update_sound_label())

    def _build_header(self) -> None:
        self.header = tk.Frame(self.root, padx=16, pady=12)
        self.header.pack(fill="x")
        self.header_art = tk.Label(self.header, bd=0)
        self.header_art.pack(side="left", padx=(0, 14))
        text = tk.Frame(self.header)
        text.pack(side="left", fill="x", expand=True)
        self.header_title = tk.Label(text, font=("Segoe UI", 16, "bold"), anchor="w")
        self.header_title.pack(fill="x")
        self.header_sub = tk.Label(text, anchor="w", justify="left", wraplength=300)
        self.header_sub.pack(fill="x")
        self.header_text = [text, self.header_title, self.header_sub]
        self.enabled_check = tk.Checkbutton(
            self.header, text="Reminders on", variable=self.vars["enabled"], font=("Segoe UI", 10, "bold")
        )
        self.enabled_check.pack(side="right", anchor="n")

    def _build_mode_cards(self, parent: ttk.Frame) -> None:
        cards = ttk.Frame(parent)
        cards.pack(fill="x")
        ttk.Label(cards, text="Reminder style", font=("Segoe UI", 10, "bold")).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 4)
        )
        for column, mode in enumerate(MODE_INFO):
            title, _ = MODE_INFO[mode]
            image = self._sprite_image(mode, target_height=48, background=None)
            card = ttk.Radiobutton(
                cards,
                text=f"  {title}",
                image=image,
                compound="left",
                value=mode,
                variable=self.vars["mode"],
                style="Card.TRadiobutton",
            )
            card.grid(row=1, column=column, sticky="we", padx=(0, 8) if column < len(MODE_INFO) - 1 else 0)
            cards.columnconfigure(column, weight=1)

    def _build_reminder_tab(self, notebook: ttk.Notebook) -> ttk.Frame:
        tab = ttk.Frame(notebook, padding=14)
        tab.columnconfigure(1, weight=1)
        row = _Row(tab)

        interval = ttk.Frame(tab)
        ttk.Spinbox(interval, from_=5, to=240, increment=5, width=6, textvariable=self.vars["interval"]).pack(
            side="left"
        )
        ttk.Label(interval, text="minutes").pack(side="left", padx=6)
        row.add("Remind me every", interval)
        self.auto_hide_box = _combo(tab, self.vars["auto_hide"], AUTO_HIDE_LABELS.values(), width=26)
        row.add("Hide by itself", self.auto_hide_box)

        # Mode-specific options: both frames sit in the same grid cell, one is shown.
        self.bottle_opts = ttk.LabelFrame(tab, text="Water bottle", padding=10)
        self.gnome_opts = ttk.LabelFrame(tab, text="Gnome", padding=10)
        self.disco_opts = ttk.LabelFrame(tab, text="Disco", padding=10)
        self.mode_opts = {"bottle": self.bottle_opts, "gnome": self.gnome_opts, "disco": self.disco_opts}
        for frame in self.mode_opts.values():
            frame.grid(row=row.next, column=0, columnspan=2, sticky="we", pady=(12, 0))
            frame.columnconfigure(1, weight=1)

        b = _Row(self.bottle_opts)
        b.add("Where on screen", _combo(self.bottle_opts, self.vars["position"], POSITION_LABELS.values(), width=22))
        b.add("Size", _combo(self.bottle_opts, self.vars["bottle_size"], SIZE_LABELS.values(), width=12))

        g = _Row(self.gnome_opts)
        g.add("The gnome says", ttk.Entry(self.gnome_opts, textvariable=self.vars["gnome_message"], width=34))
        g.add("Size", _combo(self.gnome_opts, self.vars["gnome_size"], SIZE_LABELS.values(), width=12))
        g.add("", ttk.Checkbutton(self.gnome_opts, text="Let the gnome hop around", variable=self.vars["gnome_hop"]))

        d = _Row(self.disco_opts)
        d.add(
            "",
            ttk.Checkbutton(
                self.disco_opts, text="Light show over the whole screen", variable=self.vars["disco_lights"]
            ),
        )
        d.add(
            "",
            ttk.Label(
                self.disco_opts,
                text="Soft colours that drift slowly; no strobe. The party lasts as long as 'Hide by itself',\n"
                "and you can keep working while it plays. Click a dancer to stop early.",
                style="Status.TLabel",
                justify="left",
            ),
        )
        return tab

    def _build_sound_tab(self, notebook: ttk.Notebook) -> ttk.Frame:
        tab = ttk.Frame(notebook, padding=14)
        tab.columnconfigure(1, weight=1)
        row = _Row(tab)
        row.add("", ttk.Checkbutton(tab, text="Play a sound with each reminder", variable=self.vars["sound"]))

        volume = ttk.Frame(tab)
        ttk.Scale(volume, from_=0, to=100, variable=self.vars["volume"], length=220).pack(side="left")
        self.volume_label = ttk.Label(volume, width=6)
        self.volume_label.pack(side="left", padx=8)
        row.add("Volume", volume)

        chooser = ttk.Frame(tab)
        self.sound_label = ttk.Label(chooser, width=30)
        self.sound_label.pack(side="left")
        self.sound_buttons = [
            ttk.Button(chooser, text="Choose...", command=self._choose_sound),
            ttk.Button(chooser, text="Use built-in", command=self._reset_sound),
        ]
        self.sound_buttons[0].pack(side="left", padx=(8, 4))
        self.sound_buttons[1].pack(side="left")
        row.add("Sound", chooser)
        row.add("", ttk.Button(tab, text="Play test sound", command=self._test_sound))
        return tab

    def _build_schedule_tab(self, notebook: ttk.Notebook) -> ttk.Frame:
        tab = ttk.Frame(notebook, padding=14)
        row = _Row(tab)
        quiet = ttk.Frame(tab)
        ttk.Checkbutton(quiet, text="No reminders between", variable=self.vars["quiet"]).pack(side="left")
        self.quiet_boxes = [
            _combo(quiet, self.vars["quiet_start"], TIME_CHOICES, width=7, editable=True),
            _combo(quiet, self.vars["quiet_end"], TIME_CHOICES, width=7, editable=True),
        ]
        self.quiet_boxes[0].pack(side="left", padx=6)
        ttk.Label(quiet, text="and").pack(side="left")
        self.quiet_boxes[1].pack(side="left", padx=6)
        row.add("", quiet)

        days = ttk.Frame(tab)
        for day in DAY_NAMES:
            ttk.Checkbutton(days, text=DAY_LABELS[day], variable=self.vars[f"day_{day}"]).pack(side="left", padx=(0, 6))
        row.add("Remind me on", days, pady=(14, 0))
        ttk.Label(tab, text="Tip: untick Sat and Sun for work-days only.", style="Status.TLabel").grid(
            row=row.next, column=1, sticky="w", pady=(4, 0)
        )
        return tab

    def _build_footer(self) -> None:
        footer = ttk.Frame(self.root, padding=(16, 4, 16, 12))
        footer.pack(fill="x")
        ttk.Button(footer, text="Show me a preview", command=self._preview).pack(side="left")
        ttk.Button(footer, text="Close", command=self.close).pack(side="right")
        self.save_button = tk.Button(
            footer,
            text="  Save  ",
            command=self.save,
            relief="flat",
            fg="white",
            font=("Segoe UI", 10, "bold"),
            cursor="hand2",
            padx=10,
        )
        self.save_button.pack(side="right", padx=8)
        status = ttk.Frame(self.root, padding=(16, 0, 16, 10))
        status.pack(fill="x")
        self.status = ttk.Label(status, style="Status.TLabel", text=self._initial_status())
        self.status.pack(side="left")
        more = ttk.Label(status, text="Advanced...", foreground="#3f7bc0", cursor="hand2")
        more.pack(side="right")
        more.bind("<Button-1>", lambda _e: self._open_advanced())

    # -- behaviour ------------------------------------------------------------

    def _on_mode_change(self) -> None:
        mode = self.vars["mode"].get() or "bottle"
        background, accent = THEME[mode]
        _title, description = MODE_INFO[mode]
        self.root.title(WINDOW_TITLES[mode])
        for widget in [self.header, *self.header_text, self.header_art, self.enabled_check]:
            widget.config(bg=background)
        self.enabled_check.config(activebackground=background)
        self.header_title.config(text=HEADER_TITLES[mode], fg=accent)
        self.header_sub.config(text=description)
        self.header_art.config(image=self._sprite_image(mode, target_height=72, background=background))
        self.root.iconphoto(True, self._sprite_image(mode, target_height=64, background=None))
        self.save_button.config(bg=accent, activebackground=accent, activeforeground="white")
        for name, frame in self.mode_opts.items():
            if name == mode:
                frame.grid()
            else:
                frame.grid_remove()
        self._update_sound_label()

    def _update_sound_label(self) -> None:
        if not hasattr(self, "sound_label"):
            return
        mode = self.vars["mode"].get()
        fixed = mode in ("gnome", "disco")  # these modes have their own sounds
        if mode == "gnome":
            text = "The gnome's own sound"
        elif mode == "disco":
            text = "Disco mix (bottle + gnome)"
        elif self.sound_file:
            text = Path(self.sound_file).name
        else:
            text = "Built-in bottle sound"
        self.sound_label.config(text=text)
        for button in self.sound_buttons:
            button.config(state="disabled" if fixed else "normal")

    def _update_quiet_state(self) -> None:
        state = "normal" if self.vars["quiet"].get() else "disabled"
        for box in self.quiet_boxes:
            box.config(state=state)

    def _choose_sound(self) -> None:
        chosen = filedialog.askopenfilename(
            parent=self.root, title="Choose a reminder sound", filetypes=[("WAV sound", "*.wav"), ("All files", "*.*")]
        )
        if chosen:
            try:
                sound.load_wav(Path(chosen), 100)
            except Exception as exc:
                messagebox.showerror(DISPLAY_NAME, f"That file can't be used as a sound:\n{exc}", parent=self.root)
                return
            self.sound_file = chosen
            self._update_sound_label()

    def _reset_sound(self) -> None:
        self.sound_file = None
        self._update_sound_label()

    def _test_sound(self) -> None:
        form = self._read_form()
        if sys.platform != "win32":
            self._set_status("Sound playback only works on Windows.")
            return
        settings, _ = _parse(apply_form(self.raw, form))
        sound.play(themes.resolve_sound(settings, self.base_dir), max(form.volume, 1))

    def _preview(self) -> None:
        form = self._read_form()
        problems = validate_form(form)
        if problems:
            self._show_problems(problems)
            return
        preview = self.config_path.parent / ".preview-settings.json"  # same folder: relative paths keep working
        try:
            write_json_atomic(preview, apply_form(self.raw, form))
            subprocess.Popen(_self_command("--preview", "--config", str(preview)))
        except OSError as exc:
            messagebox.showerror(DISPLAY_NAME, f"Could not start the preview:\n{exc}", parent=self.root)
            return
        self._set_status("Preview shown. Click it to make it go away.")

    def save(self) -> bool:
        form = self._read_form()
        problems = validate_form(form)
        if problems:
            self._show_problems(problems)
            return False
        data = apply_form(self.raw, form)
        try:
            write_json_atomic(self.config_path, data)
        except OSError as exc:
            messagebox.showerror(DISPLAY_NAME, f"Could not save your settings:\n{exc}", parent=self.root)
            return False
        interval_changed = form.interval_minutes != self.saved_form.interval_minutes
        self.raw, self.saved_form = data, form
        message = "Saved."
        if scheduler.is_supported() and (interval_changed or not scheduler.is_registered()):
            self.root.config(cursor="watch")
            self.root.update_idletasks()
            ok, detail = scheduler.register(form.interval_minutes)
            self.root.config(cursor="")
            message = f"Saved. {detail}" if ok else f"Saved, but: {detail}"
        elif not form.enabled:
            message = "Saved. Reminders are switched off."
        self._set_status(message)
        log.info("settings saved: %s", message)
        return True

    def close(self) -> None:
        if self._read_form() != self.saved_form:
            answer = messagebox.askyesnocancel(DISPLAY_NAME, "Save your changes before closing?", parent=self.root)
            if answer is None or (answer and not self.save()):
                return
        self.root.destroy()

    def _open_advanced(self) -> None:
        if not messagebox.askokcancel(
            DISPLAY_NAME,
            "This opens settings.json, which has every option (animations, colours, custom pictures...).\n\n"
            "Close this window first if you edit it, so your edits are not overwritten.",
            parent=self.root,
        ):
            return
        subprocess.Popen(_self_command("--open-config", "--config", str(self.config_path)))

    # -- helpers ----------------------------------------------------------------

    def _initial_status(self) -> str:
        if self.load_warnings:
            return "Some settings were invalid and were reset; save to fix them."
        return f"Version {__version__}"

    def _set_status(self, text: str) -> None:
        self.status.config(text=text)

    def _show_problems(self, problems: list[str]) -> None:
        messagebox.showwarning(DISPLAY_NAME, "Please check:\n\n- " + "\n- ".join(problems), parent=self.root)

    def _sprite_image(self, mode: str, target_height: int, background: str | None) -> tk.PhotoImage:
        """Pixel-art PhotoImage of a mode's sprite, crisp-scaled to about target_height."""
        key = f"{mode}:{target_height}:{background}"
        if key not in self._images:
            sprite = self.sprites[mode]
            image = tk.PhotoImage(width=sprite.width, height=sprite.height)
            for y, row in enumerate(sprite.pixels):
                for x, color in enumerate(row):
                    if color or background:
                        image.put(color or background, (x, y))
                    else:
                        image.transparency_set(x, y, True)
            zoom = max(1, round(target_height * self.dpi / sprite.height))
            self._images[key] = image.zoom(zoom)
        return self._images[key]

    def _center(self) -> None:
        self.root.update_idletasks()
        w, h = self.root.winfo_reqwidth(), self.root.winfo_reqheight()
        x = (self.root.winfo_screenwidth() - w) // 2
        y = max(0, (self.root.winfo_screenheight() - h) // 3)
        self.root.geometry(f"+{x}+{y}")

    def _report_error(self, exc_type, exc, tb) -> None:
        log.error("error in the settings window", exc_info=(exc_type, exc, tb))
        messagebox.showerror(
            DISPLAY_NAME, f"Something went wrong: {exc}\n\nDetails are in {paths.log_path()}", parent=self.root
        )


class _Row:
    """Tiny grid helper: label on the left, widget on the right, one row each."""

    def __init__(self, parent: tk.Misc) -> None:
        self.parent, self.row = parent, 0

    @property
    def next(self) -> int:
        self.row += 1
        return self.row - 1

    def add(self, label: str, widget: tk.Widget, pady: tuple[int, int] = (0, 8)) -> None:
        row = self.next
        if label:
            ttk.Label(self.parent, text=label).grid(row=row, column=0, sticky="w", padx=(0, 12), pady=pady)
        widget.grid(row=row, column=1, sticky="w", pady=pady)


def _combo(parent: tk.Misc, var: tk.Variable, values, width: int, editable: bool = False) -> ttk.Combobox:
    return ttk.Combobox(
        parent, textvariable=var, values=list(values), width=width, state="normal" if editable else "readonly"
    )


def _key_for(mapping: dict, label: str, default):
    return next((key for key, text in mapping.items() if text == label), default)


def _parse(data: dict):
    from .config import parse_settings

    return parse_settings(data)


def _self_command(*args: str) -> list[str]:
    """Command line that starts this app again (frozen .exe or from source)."""
    if getattr(sys, "frozen", False):
        return [sys.executable, *args]
    return [sys.executable, "-m", "pixel_water_reminder", *args]
