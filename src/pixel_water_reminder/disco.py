"""Disco mode: the gnome and the bottle dance across the screen under a disco ball.

Two full-screen windows:

* the light show: a dimmed layer with slowly drifting coloured spotlights. It is
  click-through, so you can keep working underneath. Colours change smoothly
  (one full colour cycle takes ~20 s): no strobe or fast flashing.
* the stage, on top: the disco ball and the two dancers on a see-through
  background. Clicking a dancer ends the party early.

The moves themselves live in dance.py.
"""

from __future__ import annotations

import colorsys
import contextlib
import logging
import math
import random
import sys
import time
import tkinter as tk
from dataclasses import dataclass, field

from . import DISPLAY_NAME, winapi
from .dance import MOVES, Choreography
from .easing import back_out, cubic_in
from .sprite import Sprite

log = logging.getLogger(__name__)

LIGHT_ALPHA = 0.33  # how strongly the light show tints the screen
LIGHT_COUNT = 7
COLOR_CYCLE_S = 20.0  # seconds for a spotlight to go through all colours: calm, no flashing
INTRO_S, OUTRO_S = 0.5, 0.45
_KEY_COLORS = ("#ff00fe", "#00ff01", "#010203")
_SHIMMER = ("#ffffff", "#f4f4fb", "#b9bfd6", "#7d84a3", "#ff7ad9", "#6fe8ff", "#fff3a0")


@dataclass
class Dancer:
    sprite: Sprite
    scale: int
    style: str  # "bottle" or "gnome"
    items: list[tuple[int, tuple[float, float, float, float]]] = field(default_factory=list)

    @property
    def width(self) -> int:
        return self.sprite.width * self.scale

    @property
    def height(self) -> int:
        return self.sprite.height * self.scale


class DiscoParty:
    def __init__(
        self,
        bottle: Sprite,
        gnome: Sprite,
        ball: Sprite,
        bottle_scale: int,
        gnome_scale: int,
        seconds: float,
        lights: bool = True,
        fps: int = 30,
        rng: random.Random | None = None,
    ) -> None:
        self.rng = rng or random.Random()
        self.seconds = seconds
        self.frame_ms = max(1, round(1000 / fps))
        self.closed = False
        self.ending_since: float | None = None

        self.root = tk.Tk()
        self.root.withdraw()  # invisible controller; the party happens in two Toplevels
        self.root.title(DISPLAY_NAME)
        self.root.report_callback_exception = self._report_error
        self.W, self.H = self.root.winfo_screenwidth(), self.root.winfo_screenheight()

        self.overlay = self._make_light_show() if lights else None
        used = bottle.colors_used() | gnome.colors_used() | ball.colors_used() | set(_SHIMMER)
        self.stage, self.canvas = self._make_stage(next(c for c in _KEY_COLORS if c not in used))

        self.ball_scale = max(2, round(gnome_scale * 0.9))
        self.ball_items = self._draw_ball(ball)
        self.dancers = [Dancer(bottle, bottle_scale, "bottle"), Dancer(gnome, gnome_scale, "gnome")]
        for k, dancer in enumerate(self.dancers):
            for r in dancer.sprite.rects():
                box = (r.x * dancer.scale, r.y * dancer.scale, (r.x + r.w) * dancer.scale, (r.y + r.h) * dancer.scale)
                item = self.canvas.create_rectangle(0, 0, 0, 0, fill=r.color, outline="", tags=("dancer", f"d{k}"))
                dancer.items.append((item, box))
        self.canvas.tag_bind("dancer", "<Button-1>", lambda _e: self.finish())

        order = list(MOVES)
        self.rng.shuffle(order)
        self.choreography = Choreography(order)
        self.hop_px = max(d.scale for d in self.dancers) * 6
        widest = max(d.width for d in self.dancers)
        tallest = max(d.height for d in self.dancers)
        ball_bottom = (ball.height + 2) * self.ball_scale
        self.floor = (widest / 2 + 20, self.W - widest / 2 - 20, ball_bottom + tallest + self.hop_px, self.H - 30)

        self.t0 = time.perf_counter()
        self._frame = 0
        self._tick()

    def run(self) -> None:
        self.root.mainloop()

    def finish(self) -> None:
        if self.ending_since is None:
            self.ending_since = self._now()

    # -- windows ----------------------------------------------------------------

    def _fullscreen(self, window: tk.Toplevel) -> None:
        window.overrideredirect(True)
        window.geometry(f"{self.W}x{self.H}+0+0")
        window.attributes("-topmost", True)

    def _make_light_show(self) -> tuple[tk.Toplevel, tk.Canvas, list[int]]:
        window = tk.Toplevel(self.root)
        self._fullscreen(window)
        with contextlib.suppress(tk.TclError):
            window.attributes("-alpha", 0.0)
        canvas = tk.Canvas(window, width=self.W, height=self.H, bg="#000000", highlightthickness=0, bd=0)
        canvas.pack()
        spots = [canvas.create_oval(0, 0, 0, 0, outline="") for _ in range(LIGHT_COUNT)]
        window.update_idletasks()
        winapi.make_click_through(window.winfo_id())
        return window, canvas, spots

    def _make_stage(self, key: str) -> tuple[tk.Toplevel, tk.Canvas]:
        window = tk.Toplevel(self.root)
        self._fullscreen(window)
        bg = key
        if sys.platform == "win32":
            window.attributes("-transparentcolor", key)
        elif sys.platform == "darwin":
            with contextlib.suppress(tk.TclError):
                window.attributes("-transparent", True)
                window.config(bg="systemTransparent")
                bg = "systemTransparent"
        else:
            bg = "#120a1e"  # no see-through windows here: a dark dance floor instead
        canvas = tk.Canvas(window, width=self.W, height=self.H, bg=bg, highlightthickness=0, bd=0)
        canvas.pack()
        window.update_idletasks()
        winapi.make_notification_window(window.winfo_id())
        window.lift()
        return window, canvas

    def _draw_ball(self, ball: Sprite) -> list[int]:
        s = self.ball_scale
        left = (self.W - ball.width * s) / 2
        shimmer = []
        for r in ball.rects():
            item = self.canvas.create_rectangle(
                left + r.x * s, r.y * s, left + (r.x + r.w) * s, (r.y + r.h) * s, fill=r.color, outline=""
            )
            if r.color in _SHIMMER:  # the mirror tiles sparkle; the rim and string stay put
                shimmer.append(item)
        return shimmer

    # -- animation --------------------------------------------------------------

    def _now(self) -> float:
        return time.perf_counter() - self.t0

    def _tick(self) -> None:
        if self.closed:
            return
        t = self._now()
        if self.ending_since is None and t >= self.seconds:
            self.ending_since = t
        if self.ending_since is not None:
            fade = min(1.0, (t - self.ending_since) / OUTRO_S)
            grow = 1 - cubic_in(fade)
        else:
            fade = 0.0
            grow = back_out(min(1.0, t / INTRO_S))

        self._draw_dancers(t, grow)
        if self._frame % 3 == 0:
            for item in self.ball_items:
                self.canvas.itemconfigure(item, fill=self.rng.choice(_SHIMMER))
        if self.overlay:
            self._draw_lights(t, intro=min(1.0, t / 0.6), fade=fade)
        self._frame += 1

        if self.ending_since is not None and fade >= 1.0:
            self._close()
            return
        self.root.after(self.frame_ms, self._tick)

    def _draw_dancers(self, t: float, grow: float) -> None:
        left, right, top, bottom = self.floor
        for k, dancer in enumerate(self.dancers):
            pose = self.choreography.pose(t, k, dancer.style)
            x = left + (right - left) * pose.u
            y = top + (bottom - top) * pose.v - pose.lift * self.hop_px * grow
            sx, sy = pose.scale_x * grow, pose.scale_y * grow
            w, h = dancer.width, dancer.height
            for item, (x0, y0, x1, y1) in dancer.items:
                self.canvas.coords(
                    item, x + (x0 - w / 2) * sx, y + (y0 - h) * sy, x + (x1 - w / 2) * sx, y + (y1 - h) * sy
                )

    def _draw_lights(self, t: float, intro: float, fade: float) -> None:
        window, canvas, spots = self.overlay
        with contextlib.suppress(tk.TclError):
            window.attributes("-alpha", LIGHT_ALPHA * intro * (1 - fade))
        radius = min(self.W, self.H) * 0.22
        for i, spot in enumerate(spots):
            a = i * 2.39996  # golden angle: spread the spotlights out
            cx = self.W * (0.5 + 0.42 * math.sin(t * 0.21 + a))
            cy = self.H * (0.5 + 0.40 * math.sin(t * 0.17 + 1.7 * a))
            hue = (i / LIGHT_COUNT + t / COLOR_CYCLE_S) % 1.0
            r, g, b = colorsys.hsv_to_rgb(hue, 0.85, 1.0)
            canvas.coords(spot, cx - radius, cy - radius, cx + radius, cy + radius)
            canvas.itemconfigure(spot, fill=f"#{int(r * 255):02x}{int(g * 255):02x}{int(b * 255):02x}")

    def _close(self) -> None:
        if self.closed:
            return
        self.closed = True
        with contextlib.suppress(tk.TclError):
            self.root.destroy()

    def _report_error(self, exc_type, exc, tb) -> None:
        log.error("error in disco mode", exc_info=(exc_type, exc, tb))
        self._close()
