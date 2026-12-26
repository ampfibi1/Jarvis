"""Shows on the screen how the water ball becomes the JARVIS window, and back (door.py).

One more layered window lies over the JARVIS window while the water moves. Like the ball it
never takes the keyboard and is left out of screen pictures. The JARVIS window is opened
under it unseen ("cloaked"), so that it is ready when the water opens.
"""

from __future__ import annotations

import ctypes
import logging
import sys
import time
import tkinter as tk
from collections.abc import Callable
from concurrent.futures import Future
from ctypes import wintypes
from typing import Any

from jarvis_desktop import window_kit as kit
from jarvis_desktop.door import LENGTH, SWAP, Ball, Box, Way, draw, shape
from jarvis_desktop.island import LARGE
from jarvis_desktop.island_window import (
    _GWL_EXSTYLE,
    _LAYERED,
    _NOACTIVATE,
    _NOMOVE_NOSIZE_NOACTIVATE,
    _TOOLWINDOW,
    _TRANSPARENT,
    _ULW_ALPHA,
    IslandWindow,
    _BlendFunction,
    _Canvas,
    _user32,
    animations_on,
    leave_out_of_pictures,
)
from jarvis_desktop.water import door_studio, studio

log = logging.getLogger(__name__)


def _library() -> Any:
    if sys.platform != "win32":
        raise OSError("Windows only")
    return ctypes.WinDLL("dwmapi")


_dwm = _library()
_NO_TRANSITIONS, _FRAME, _CLOAK = 3, 9, 13
_TOPMOST, _NOT_TOPMOST = -1, -2
LONGEST_FRAME = 0.05  # after a hiccup it goes on where it was instead of jumping
PATIENCE = 1.5  # seconds for one picture; then the window opens or closes without water


def _set(hwnd: int, what: int, on: bool) -> None:
    value = wintypes.BOOL(on)
    _dwm.DwmSetWindowAttribute(wintypes.HWND(hwnd), what, ctypes.byref(value), 4)


class WaterDoor:
    def __init__(self, root: tk.Tk, island: IslandWindow) -> None:
        self._root, self._island = root, island
        self.way: Way | None = None  # under way now
        self._canvas: _Canvas | None = None
        self._picture: Future[Any] | None = None
        self._asked = 0.0
        self._late: Future[Any] | None = None  # given up, but the driver still works on it
        self._through_until = 0.0
        self._is_through = False
        self._job: str | None = None
        self.top = tk.Toplevel(root)
        self.top.withdraw()
        self.top.overrideredirect(True)
        self.top.title("")
        self.top.update_idletasks()
        self.hwnd = int(self.top.wm_frame(), 16)
        # The graphics driver needs a moment for a new program: not at the first click.
        self._warm = root.after(1500, self._warm_up)

    # --- what the JARVIS window asks for -------------------------------------------------
    @property
    def holds_ball(self) -> bool:
        """The ball is part of the water now."""
        return self.way is not None

    def possible(self) -> bool:
        busy = self._late is not None and not self._late.done()
        return animations_on() and self._island.works and not studio().no_chip and not busy

    def open(self, then: Callable[[], None]) -> None:
        """From the ball to the window, which is still hidden. ``then`` when it can be used."""
        self.finish()  # before anything of the new way: the old one may hide the window
        window = self._frame_of_root()
        _set(window, _NO_TRANSITIONS, True)
        _set(window, _CLOAK, True)
        self._root.deiconify()
        self._root.update_idletasks()
        self._start("open", then)

    def close(self, then: Callable[[], None]) -> None:
        """From the window to the ball. ``then`` when the ball is back."""
        self._start("close", then)

    def finish(self) -> None:
        """To the end at once."""
        if self.way is None:
            return
        if self._job is not None:
            self._root.after_cancel(self._job)
            self._job = None
        way, self.way = self.way, None
        self._swap(way)
        then, picture = self._then, self._picture
        self._picture = None
        canvas = self._canvas
        if picture is not None and canvas is not None and not picture.done():
            # It is drawn into this memory, perhaps for long: nobody waits for that here.
            self._late, self._canvas = picture, None
            picture.add_done_callback(lambda _p: canvas.close())
        if way == "close":
            self._island.arrive(self._flow, self._clock, self._put_away)
        else:
            self._put_away()
        then()

    def let_through(self, x: int, y: int) -> None:
        """JARVIS uses the mouse and means what is underneath. From the agent's thread."""
        if self.way is not None:
            self._through_until = time.monotonic() + 0.4
            self._style(through=True)

    def destroy(self) -> None:
        self._root.after_cancel(self._warm)
        self.finish()
        self._put_away()
        self.top.destroy()

    # --- on the way ----------------------------------------------------------------------
    def _frame_of_root(self) -> int:
        self._root.update_idletasks()
        return int(self._root.wm_frame(), 16)

    def _box(self) -> Box:
        """What one sees of the window: without the wide invisible edge Windows gives it."""
        r = wintypes.RECT()
        window = wintypes.HWND(self._frame_of_root())
        if _dwm.DwmGetWindowAttribute(window, _FRAME, ctypes.byref(r), ctypes.sizeof(r)) != 0:
            _user32.GetWindowRect(window, ctypes.byref(r))
        return Box(r.left, r.top, r.right - r.left, r.bottom - r.top, kit.corner(self._root))

    def _start(self, way: Way, then: Callable[[], None]) -> None:
        self.finish()
        self._then = then
        self._t, self._last = 0.0, time.monotonic()
        self._swapped = self._seen = False
        self._target, scale = self._box(), self._island.scale
        at = self._island.place if way == "open" else self._island.home
        self._ball = Ball(*at)
        self._look, self._flow, self._clock = self._island.water
        room = round(40 * scale)
        width = max(self._target.width, LARGE * 1.5 * scale) + room
        height = max(self._target.height, LARGE * 1.5 * scale) + room
        if self._canvas is not None:
            self._canvas.close()
            self._canvas = None
        try:
            self._canvas = _Canvas(int(width), int(height))
        except OSError:
            log.exception("no memory for the water")
        self.way = way
        if self._canvas is None:
            self.finish()
            return
        self._style(through=False)
        self._ask()
        self._step()

    def _style(self, through: bool) -> None:
        self._is_through = through
        style = _user32.GetWindowLongW(self.hwnd, _GWL_EXSTYLE)
        style |= _LAYERED | _TOOLWINDOW | _NOACTIVATE
        style = style | _TRANSPARENT if through else style & ~_TRANSPARENT
        _user32.SetWindowLongW(self.hwnd, _GWL_EXSTYLE, ctypes.c_long(style).value)

    def _ask(self) -> None:
        assert self.way is not None and self._canvas is not None
        canvas = self._canvas

        def into(width: int, height: int) -> tuple[int, int]:
            if width > canvas.width or height > canvas.height:
                raise ValueError("the water is larger than its picture")
            return canvas.address, canvas.width

        self._asked = time.monotonic()
        now = shape(self.way, self._t, self._ball, self._target, self._island.scale)
        self._picture = door_studio().ask(
            draw, now, self._look, self._flow, self._clock, self._island.scale, into
        )

    def _step(self) -> None:
        self._job = None
        if self.way is None or self._picture is None:
            return
        if not self._picture.done():
            if time.monotonic() - self._asked > PATIENCE:
                log.warning("the graphics driver takes too long: no water this time")
                self.finish()
                return
            self._job = self._root.after(1, self._step)
            return
        try:
            place = self._picture.result()
            self._picture = None
            if place is None:  # no graphics chip: the window simply opens or closes
                self.finish()
                return
            self._show(*place)
            if self._t >= SWAP[self.way] and not self._swapped:
                self._swap(self.way)
            if self._through_until and time.monotonic() > self._through_until:
                self._through_until = 0.0
                self._style(through=self.way == "open" and self._swapped)
            if self._t >= LENGTH[self.way]:
                self.finish()
                return
            now = time.monotonic()
            dt, self._last = min(LONGEST_FRAME, now - self._last), now
            # One picture is drawn at the very moment the window changes under the water.
            swap = SWAP[self.way]
            self._t = swap if self._t < swap <= self._t + dt else self._t + dt
            self._t = min(self._t, LENGTH[self.way])
            self._clock += dt
            self._flow += self._look.pace * dt
            self._ask()
        except Exception:  # never leave the window under water
            log.exception("the water between ball and window failed")
            self.finish()
            return
        self._job = self._root.after(1, self._step)

    def _show(self, left: int, top: int, width: int, height: int) -> None:
        assert self._canvas is not None
        blend = _BlendFunction(0, 0, 255, 1)
        _user32.UpdateLayeredWindow(
            self.hwnd,
            None,
            ctypes.byref(wintypes.POINT(left, top)),
            ctypes.byref(wintypes.SIZE(width, height)),
            self._canvas.dc,
            ctypes.byref(wintypes.POINT(0, 0)),
            0,
            ctypes.byref(blend),
            _ULW_ALPHA,
        )
        if not self._seen:
            self._seen = True
            self.top.geometry(f"{width}x{height}+{left}+{top}")
            self.top.deiconify()
            self._style(through=False)
            leave_out_of_pictures(self.hwnd)
            _user32.SetWindowPos(self.hwnd, -1, 0, 0, 0, 0, _NOMOVE_NOSIZE_NOACTIVATE)
            if self.way == "open":
                self._island.leave()

    def _swap(self, way: Way) -> None:
        """The window comes or goes while the water covers all of it."""
        if self._swapped:
            return
        self._swapped = True
        window = self._frame_of_root()
        if way == "open":
            # Windows keeps a program that is not in front from raising its window. Above
            # all others for a moment, then a normal window again: that is allowed.
            for layer in (_TOPMOST, _NOT_TOPMOST):
                _user32.SetWindowPos(window, layer, 0, 0, 0, 0, _NOMOVE_NOSIZE_NOACTIVATE)
            _set(window, _CLOAK, False)
            self._root.focus_force()
            _user32.SetWindowPos(self.hwnd, -1, 0, 0, 0, 0, _NOMOVE_NOSIZE_NOACTIVATE)
            self._style(through=True)  # the window can be used from now on
        else:
            _set(window, _NO_TRANSITIONS, True)
            self._root.withdraw()
        _set(window, _NO_TRANSITIONS, False)

    def _put_away(self) -> None:
        if self.way is not None:  # the next one has begun
            return
        self.top.withdraw()
        if self._canvas is not None:
            self._canvas.close()
            self._canvas = None

    def _warm_up(self) -> None:
        if self.way is not None:
            return
        self._spare = ctypes.create_string_buffer(64 * 64 * 4)
        here = (ctypes.addressof(self._spare), 64)
        ball = shape("open", 0, Ball(20, 20, 10), Box(0, 0, 40, 40))
        look = self._island.water[0]
        door_studio().ask(draw, ball, look, 0.0, 0.0, 1.0, lambda _w, _h: here)
