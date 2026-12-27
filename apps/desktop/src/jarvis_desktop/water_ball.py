"""The water ball on a page of the JARVIS window: the same one as at the top of the screen."""

from __future__ import annotations

import io
import logging
import sys
import time
import tkinter as tk
from collections.abc import Callable
from concurrent.futures import Future
from tkinter import ttk
from typing import Any

from PIL import Image

from jarvis_desktop import window_kit as kit
from jarvis_desktop.island import LOOKS, SIDE, Island, murmur
from jarvis_desktop.island_art import Scene, draw
from jarvis_desktop.water import studio

log = logging.getLogger(__name__)

FRAME_MS, HIDDEN_MS, STILL_MS, FAILED_MS = 50, 500, 500, 2000


def _moves() -> bool:
    if sys.platform == "linux":
        from jarvis_desktop import overlay_x11

        return overlay_x11.animations_on()
    if sys.platform == "darwin":
        from jarvis_desktop import overlay_mac

        return overlay_mac.animations_on()
    if sys.platform != "win32":
        return False
    from jarvis_desktop.island_window import animations_on

    return animations_on()


class WaterBall(ttk.Label):
    """Its colour and its flow say what JARVIS does. It rests while nobody can see it."""

    def __init__(
        self,
        parent: tk.Misc,
        size: int,
        status: Callable[[], dict[str, Any] | None],
        on: str = kit.CARD,
    ) -> None:
        # Room of its own from the start, so that the page does not jump.
        side = kit.px(size)
        self._photo = tk.PhotoImage(master=parent, width=side, height=side)
        super().__init__(parent, image=self._photo, background=on)
        self._status, self._ground, self._scale = status, on, side / SIDE
        self._island = Island()
        self._flow, self._clock, self._last = 3.0, 5.0, time.monotonic()
        self._picture: Future[Image.Image] | None = None
        self._job = self.after(1, self._tick)
        self.bind("<Destroy>", lambda _e: self.after_cancel(self._job))

    def seen(self) -> bool:
        """Not while the window is minimised, hidden or closed."""
        away = str(self.winfo_toplevel().state()) in ("iconic", "withdrawn")
        return not away and bool(self.winfo_viewable())

    def _tick(self) -> None:
        try:
            wait = self._frame()
        except tk.TclError:  # the window is closing
            return
        except Exception:
            log.exception("the water ball could not be drawn")
            wait = FAILED_MS
        self._job = self.after(wait, self._tick)

    def _frame(self) -> int:
        if self._picture is not None:
            if not self._picture.done():
                return 6
            done, self._picture = self._picture, None
            self._show(done.result())
            if not _moves():
                return STILL_MS
        if not self.seen():
            self._last = time.monotonic()
            return HIDDEN_MS
        now = time.monotonic()
        dt, self._last = min(0.25, now - self._last), now
        mode = self._island.mode(self._status(), now)
        self._clock += dt
        self._flow += LOOKS[mode].pace * dt
        scene = Scene(
            self._scale,
            (SIDE / 2, SIDE / 2),
            SIDE * 0.42,
            LOOKS[mode],
            self._flow,
            self._clock,
            murmur(self._clock) if mode == "listening" else 0.0,
            1.0 if mode in ("working", "thinking") else 0.0,
        )
        self._picture = studio().ask(draw, scene)
        return studio().at_rest(FRAME_MS) if mode == "idle" else FRAME_MS

    def _show(self, picture: Image.Image) -> None:
        ground = Image.new("RGBA", picture.size, self._ground)
        ground.alpha_composite(picture.convert("RGBA"))
        data = io.BytesIO()
        ground.convert("RGB").save(data, "PPM")  # Tk reads this one fastest
        self._photo.configure(data=data.getvalue())
