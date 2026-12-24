"""The STOP button of the JARVIS window: red water that splashes when it is pressed."""

from __future__ import annotations

import sys
import time
import tkinter as tk
from collections.abc import Callable, Mapping
from concurrent.futures import Future
from tkinter import ttk
from typing import Any

from PIL import Image, ImageDraw

from jarvis_desktop import window_kit as kit
from jarvis_desktop.island import STOP_LOOK
from jarvis_desktop.water import Body, Water, paint, shape_values, studio
from jarvis_desktop.water_gl import Painter, Value

WIDTH, HEIGHT = 120, 62  # units; it grows in width
THICK = 23  # half of the water's height
PACE = 0.6  # how fast it flows
TICK_MS, HIDDEN_MS = 50, 400


def _moving() -> bool:
    if sys.platform != "win32":
        return True
    from jarvis_desktop.island_window import animations_on

    return animations_on()


def _picture(
    painter: Painter | None,
    size: tuple[float, float],
    scale: float,
    values: Mapping[str, Value],
    focus: bool,
) -> tuple[int, int, bytes]:
    """The water on the window's own colour, in the format Tk reads fastest."""
    water = paint(painter, size, scale, values).convert("RGBA")
    flat = Image.new("RGBA", water.size, kit.CARD)
    if focus:
        box, line = (1, 1, water.width - 2, water.height - 2), max(1, round(1.5 * scale))
        ImageDraw.Draw(flat).rounded_rectangle(box, 12 * scale, outline=kit.ACCENT, width=line)
    flat.alpha_composite(water)
    return water.width, water.height, flat.convert("RGB").tobytes()


class WaterButton(ttk.Frame):
    """A real button (Tab, Space, screen readers) with water behind its words."""

    def __init__(self, parent: tk.Misc, text: str, command: Callable[[], object]) -> None:
        super().__init__(parent, width=kit.px(WIDTH), height=kit.px(HEIGHT), style="Card.TFrame")
        self._scale = kit.px(100) / 100
        self._water = Water()
        self._flow, self._last = 3.0, time.monotonic()
        self._asked: Future[tuple[int, int, bytes]] | None = None
        self._drawn: tuple[int, bool] | None = None  # width and focus of the last picture
        self._mouse: int | None = None
        self._photo = tk.PhotoImage(master=self)
        self.button = ttk.Button(
            self,
            text=text,
            command=command,
            image=self._photo,
            compound="center",
            style="Water.TButton",
            cursor="hand2",
        )
        self.button.place(relwidth=1, relheight=1)
        self.button.bind("<ButtonPress-1>", self._press, add="+")
        self.button.bind("<Motion>", self._stir, add="+")
        self.button.bind("<Leave>", self._leave, add="+")
        self.bind("<Destroy>", self._stop, add="+")
        self._job = self.after(1, self._tick)

    def _body(self) -> Body:
        wide = max(2.2 * THICK, self.winfo_width() / self._scale)
        return wide / 2, HEIGHT / 2 + 2, wide / 2 - 4, THICK

    def _at(self, x: int) -> float:
        return min(1.0, max(0.0, x / max(1, self.winfo_width())))

    def _press(self, e: Any) -> None:
        self._water.splash(self._body(), self._at(e.x), 0.8)

    def _stir(self, e: Any) -> None:
        """The water parts where the mouse goes through it."""
        if self._mouse is not None:
            moved = min(1.0, abs(e.x - self._mouse) / (24 * self._scale))
            self._water.poke(self._at(e.x), 1.2 * moved)
        self._mouse = e.x

    def _leave(self, _e: Any) -> None:
        self._mouse = None

    def _stop(self, e: Any) -> None:
        if e.widget is self:
            self.after_cancel(self._job)

    def _tick(self) -> None:
        self._job = self.after(self._frame(), self._tick)

    def _frame(self) -> int:
        if not self.winfo_viewable() or self.winfo_width() < 10:
            return HIDDEN_MS if self._drawn else 20
        if self._asked is not None:
            if not self._asked.done():
                return 8
            done, self._asked = self._asked, None
            width, height, data = done.result()
            self._photo.configure(data=b"P6 %d %d 255\n" % (width, height) + data, format="ppm")
        now = time.monotonic()
        dt, self._last = min(0.1, now - self._last), now
        state = (self.winfo_width(), self.button.instate(["focus"]))
        body = self._body()
        if _moving():
            self._flow += dt * PACE
            self._water.step(dt, body, wild=STOP_LOOK.wild)
        elif self._drawn == state:
            return HIDDEN_MS  # nothing moves, so nothing has to be drawn
        self._drawn = state
        size = (state[0] / self._scale, HEIGHT)
        values = {**shape_values(size, body, STOP_LOOK, self._flow, 1.0), **self._water.values()}
        self._asked = studio().ask(_picture, size, self._scale, values, state[1])
        return TICK_MS
