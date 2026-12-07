"""The popup window.

States::

    IN  --(arrived)-->  IDLE  --(click / auto-dismiss)-->  OUT  --(gone)-->  DONE
     \\------------------(click while coming in)--------------^

Entrances: "slide" (the window moves in from a screen edge: bottle mode),
"pop" (the art grows from its feet with a little overshoot: gnome mode) or
"none". While IDLE the art can hop (gnome mode) and a speech bubble shows the
message. Without hopping, IDLE does no work at all.
"""

from __future__ import annotations

import contextlib
import enum
import logging
import sys
import time
import tkinter as tk
from collections.abc import Callable

from . import DISPLAY_NAME, winapi
from .easing import EASINGS, Easing, linear
from .layout import Layout, Point
from .themes import PopupSpec

log = logging.getLogger(__name__)

# Candidate colors for Windows' "-transparentcolor" key. The first one the art
# does not use is chosen, so a sprite can never punch holes in itself.
_KEY_COLORS = ("#ff00ff", "#00ff01", "#010203", "#fe01fd")
_INK = "#2a1d24"
_BUBBLE = "#fffdf5"
HOP_EVERY_MS = 1500
HOP_MS = 360


class State(enum.Enum):
    IN = "in"
    IDLE = "idle"
    OUT = "out"
    DONE = "done"


class Popup:
    def __init__(self, spec: PopupSpec) -> None:
        self.spec = spec
        self.frame_ms = max(1, round(1000 / spec.fps))
        self.state = State.IN
        self._job: str | None = None
        self._dismiss_job: str | None = None
        self._closed = False

        self.root = tk.Tk()
        self.root.title(DISPLAY_NAME)
        self.root.resizable(False, False)
        self.root.overrideredirect(True)
        self.root.report_callback_exception = self._report_error
        bg = self._make_background_transparent(spec)
        self.root.attributes("-topmost", True)
        self.canvas = tk.Canvas(self.root, bg=bg, highlightthickness=0, bd=0)
        self.canvas.pack()

        s = spec.scale
        self.art_w, self.art_h = spec.sprite.width * s, spec.sprite.height * s
        bubble_w, bubble_h = self._create_bubble(spec.message, s) if spec.message else (0, 0)
        self.hop_px = 4 * s if spec.hop else 0
        overshoot = round(self.art_h * 0.12) if spec.entrance == "pop" else 0  # room for back_out easing
        width = max(round(self.art_w * (1.15 if spec.entrance == "pop" else 1)), bubble_w)
        height = bubble_h + max(self.hop_px, overshoot) + self.art_h
        self.canvas.config(width=width, height=height)
        self.art_x, self.art_y = (width - self.art_w) / 2, height - self.art_h  # art stands on the bottom edge
        if spec.message:
            self.canvas.move("bubble", (width - bubble_w) / 2, 0)

        self._art_items: list[tuple[int, tuple[float, float, float, float]]] = []
        for r in spec.sprite.rects():
            box = (r.x * s, r.y * s, (r.x + r.w) * s, (r.y + r.h) * s)
            item = self.canvas.create_rectangle(0, 0, 0, 0, fill=r.color, outline="", tags="art")
            self._art_items.append((item, box))
        if spec.clickable:
            self.canvas.tag_bind("art", "<Button-1>", lambda _e: self.dismiss())
            self.canvas.tag_bind("bubble", "<Button-1>", lambda _e: self.dismiss())

        area = winapi.work_area() or winapi.Rect(0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight())
        self.layout = Layout.compute(area, width, height, spec.position, spec.margin, spec.entrance)
        log.debug("layout %s", self.layout)

        self._set_art(0.0 if spec.entrance == "pop" else 1.0)
        self._show_bubble(spec.entrance != "pop")
        self._move(self.layout.hidden)  # positioned before the window is first mapped: no flash
        self.root.update_idletasks()  # map it so the Win32 frame window exists
        winapi.make_notification_window(self.root.winfo_id())
        self._enter()

    # -- public -------------------------------------------------------------

    def run(self) -> None:
        self.root.mainloop()

    def dismiss(self) -> None:
        """Leave the way we came (from wherever we are now) and quit."""
        if self.state not in (State.IN, State.IDLE):
            return
        self._cancel_all()
        self.state = State.OUT
        self._set_art(self._art_k, 0)
        self._show_bubble(False)
        ease = EASINGS[self.spec.easing_out]
        if self.spec.entrance == "pop":
            k0 = self._art_k
            self._animate(self.spec.out_ms, ease, lambda e: self._set_art(k0 * (1 - e)), self._close)
        elif self.layout.hidden != self.layout.rest:
            start, end = self._pos, self.layout.hidden
            self._animate(self.spec.out_ms, ease, lambda e: self._move(_lerp(start, end, e)), self._close)
        else:
            self._close()

    # -- entrance / idle ----------------------------------------------------

    def _enter(self) -> None:
        ease = EASINGS[self.spec.easing_in]
        if self.spec.entrance == "pop":
            self._animate(self.spec.in_ms, ease, self._set_art, self._arrived)
        else:
            start, end = self.layout.hidden, self.layout.rest
            self._animate(
                self.spec.in_ms if start != end else 0, ease, lambda e: self._move(_lerp(start, end, e)), self._arrived
            )

    def _arrived(self) -> None:
        self.state = State.IDLE
        self._show_bubble(True)
        if self.spec.auto_dismiss_seconds > 0:
            self._dismiss_job = self.root.after(round(self.spec.auto_dismiss_seconds * 1000), self.dismiss)
        if self.hop_px:
            self._job = self.root.after(HOP_EVERY_MS, self._hop)

    def _hop(self) -> None:
        def frame(p: float) -> None:
            self._set_art(1.0, -self.hop_px * 4 * p * (1 - p))  # parabola: up and back down

        def landed() -> None:
            self._set_art(1.0, 0)
            self._job = self.root.after(HOP_EVERY_MS, self._hop)

        self._animate(HOP_MS, linear, frame, landed)

    # -- animation engine ---------------------------------------------------

    def _animate(
        self, duration_ms: int, ease: Easing, frame: Callable[[float], None], done: Callable[[], None]
    ) -> None:
        """Call ``frame(eased progress)`` every frame for ``duration_ms``, then ``done()``."""
        self._cancel(self._job)
        t0 = time.perf_counter()

        def tick() -> None:
            self._job = None
            p = 1.0 if duration_ms <= 0 else min((time.perf_counter() - t0) * 1000 / duration_ms, 1.0)
            frame(ease(p))
            if p < 1.0:
                self._job = self.root.after(self.frame_ms, tick)
            else:
                done()

        tick()

    def _set_art(self, k: float, dy: float = 0.0) -> None:
        """Draw the art at size ``k`` (1 = normal), anchored at its feet, raised by ``-dy``."""
        self._art_k = k
        cx, base = self.art_x + self.art_w / 2, self.art_y + self.art_h
        for item, (x0, y0, x1, y1) in self._art_items:
            self.canvas.coords(
                item,
                cx + (x0 - self.art_w / 2) * k,
                base + (y0 - self.art_h) * k + dy,
                cx + (x1 - self.art_w / 2) * k,
                base + (y1 - self.art_h) * k + dy,
            )

    def _move(self, pos: Point) -> None:
        self._pos = pos
        self.root.geometry(f"+{pos.x}+{pos.y}")

    # -- speech bubble ------------------------------------------------------

    def _create_bubble(self, message: str, s: int) -> tuple[int, int]:
        """Draw a pixel-style speech bubble at the canvas origin; return its size."""
        font = (
            ("Segoe UI", -max(14, round(s * 2.6)), "bold")
            if sys.platform == "win32"
            else ("Helvetica", -max(14, round(s * 2.6)), "bold")
        )
        pad, border, tail = 2 * s, max(2, s // 2), 3 * s
        wrap = max(200, round(self.spec.sprite.width * s * 1.8))
        text = self.canvas.create_text(
            0, 0, text=message, font=font, fill=_INK, width=wrap, justify="center", anchor="nw", tags="bubble"
        )
        x0, y0, x1, y1 = self.canvas.bbox(text)
        w, h = (x1 - x0) + 2 * (pad + border), (y1 - y0) + 2 * (pad + border)
        self.canvas.move(text, pad + border - x0, pad + border - y0)
        # box with "pixel" corners, then a stepped tail pointing down at the art
        c = border
        self.canvas.create_rectangle(c, 0, w - c, h, fill=_INK, outline="", tags=("bubble", "bubble_bg"))
        self.canvas.create_rectangle(0, c, w, h - c, fill=_INK, outline="", tags=("bubble", "bubble_bg"))
        self.canvas.create_rectangle(c, c, w - c, h - c, fill=_BUBBLE, outline="", tags=("bubble", "bubble_bg"))
        mid = w // 2
        for i in range(3):  # stepped pixel tail, widest at the top
            half, top, bottom = (3 - i) * s, h - c + i * s, h + (i + 1) * s
            self.canvas.create_rectangle(
                mid - half, top, mid + half, bottom, fill=_INK, outline="", tags=("bubble", "bubble_bg")
            )
            if half > border:
                inner_bottom = bottom - border if i == 2 else bottom
                self.canvas.create_rectangle(
                    mid - half + border,
                    top,
                    mid + half - border,
                    inner_bottom,
                    fill=_BUBBLE,
                    outline="",
                    tags=("bubble", "bubble_bg"),
                )
        self.canvas.tag_lower("bubble_bg", text)
        return w, h + tail + s

    def _show_bubble(self, visible: bool) -> None:
        self.canvas.itemconfigure("bubble", state="normal" if visible else "hidden")

    # -- plumbing -----------------------------------------------------------

    def _make_background_transparent(self, spec: PopupSpec) -> str:
        if sys.platform == "win32":
            used = spec.sprite.colors_used() | {_INK, _BUBBLE}
            key = next((c for c in _KEY_COLORS if c not in used), _KEY_COLORS[0])
            self.root.attributes("-transparentcolor", key)
            return key
        if sys.platform == "darwin":
            with contextlib.suppress(tk.TclError):
                self.root.attributes("-transparent", True)
                self.root.config(bg="systemTransparent")
                return "systemTransparent"
        log.debug("no transparent windows on this platform; using a plain background")
        return "#202428"

    def _cancel(self, job: str | None) -> None:
        if job is not None:
            with contextlib.suppress(tk.TclError):
                self.root.after_cancel(job)

    def _cancel_all(self) -> None:
        self._cancel(self._job)
        self._cancel(self._dismiss_job)
        self._job = self._dismiss_job = None

    def _close(self) -> None:
        if self._closed:
            return
        self.state = State.DONE
        self._closed = True
        self._cancel_all()
        with contextlib.suppress(tk.TclError):
            self.root.destroy()

    def _report_error(self, exc_type, exc, tb) -> None:
        log.error("error in the popup", exc_info=(exc_type, exc, tb))
        self._close()


def _lerp(a: Point, b: Point, e: float) -> Point:
    return Point(round(a.x + (b.x - a.x) * e), round(a.y + (b.y - a.y) * e))
