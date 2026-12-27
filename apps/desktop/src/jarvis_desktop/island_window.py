"""Puts the island on the desktop.

On Windows a layered window (per-pixel transparency) owned by the JARVIS window's thread.
It never takes the keyboard focus, is not in the taskbar, and is left out of screen
pictures, so neither the AI nor the phone sees it. What Linux does in another way is in
`island_x11`.
"""

from __future__ import annotations

import ctypes
import logging
import math
import sys
import time
import tkinter as tk
from collections.abc import Callable
from concurrent.futures import Future
from ctypes import wintypes
from typing import Any

from PIL import Image

from jarvis_desktop.island import (
    LARGE,
    LOOKS,
    RGB,
    SIDE,
    SMALL,
    TOP,
    Island,
    Look,
    Mode,
    Spring,
    Stir,
    murmur,
)
from jarvis_desktop.island_art import Scene, draw
from jarvis_desktop.water import studio

log = logging.getLogger(__name__)

IDLE_MS, ACTIVE_MS, STIRRED_MS = 60, 33, 16  # about 16, 30 and 60 pictures a second
STILL_MS = 250  # when Windows animations are switched off
STATUS_SECONDS = 0.2
THROUGH_SECONDS = 0.4
REFUSED_SECONDS = 3.0  # then it tries again

_GWL_EXSTYLE = -20
_LAYERED, _TOOLWINDOW, _NOACTIVATE, _TRANSPARENT = 0x80000, 0x80, 0x08000000, 0x20
_NOMOVE_NOSIZE_NOACTIVATE = 0x0001 | 0x0002 | 0x0010
_EXCLUDE_FROM_CAPTURE = 0x11
_CLIENT_AREA_ANIMATION = 0x1042
_ULW_ALPHA = 2


class _BlendFunction(ctypes.Structure):
    _fields_ = (
        ("op", ctypes.c_ubyte),
        ("flags", ctypes.c_ubyte),
        ("alpha", ctypes.c_ubyte),
        ("format", ctypes.c_ubyte),
    )


class _BitmapInfoHeader(ctypes.Structure):
    _fields_ = (
        ("size", wintypes.DWORD),
        ("width", ctypes.c_long),
        ("height", ctypes.c_long),
        ("planes", wintypes.WORD),
        ("bits", wintypes.WORD),
        ("compression", wintypes.DWORD),
        ("image_size", wintypes.DWORD),
        ("x_ppm", ctypes.c_long),
        ("y_ppm", ctypes.c_long),
        ("used", wintypes.DWORD),
        ("important", wintypes.DWORD),
    )


class _MonitorInfo(ctypes.Structure):
    _fields_ = (
        ("size", wintypes.DWORD),
        ("monitor", wintypes.RECT),
        ("work", wintypes.RECT),
        ("flags", wintypes.DWORD),
    )


def _libraries() -> tuple[Any, Any]:
    if sys.platform != "win32":
        raise OSError("Windows only")
    # Own copies: tools/win32.py declares argument types on its own ones.
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    handle, integer = wintypes.HANDLE, ctypes.c_int
    user32.GetDC.argtypes = (wintypes.HWND,)
    user32.GetDC.restype = handle
    user32.ReleaseDC.argtypes = (wintypes.HWND, handle)
    user32.GetWindowLongW.argtypes = (wintypes.HWND, integer)
    user32.SetWindowLongW.argtypes = (wintypes.HWND, integer, ctypes.c_long)
    user32.SetWindowPos.argtypes = (
        wintypes.HWND,
        wintypes.HWND,
        integer,
        integer,
        integer,
        integer,
        wintypes.UINT,
    )
    user32.SetWindowDisplayAffinity.argtypes = (wintypes.HWND, wintypes.DWORD)
    user32.GetDpiForWindow.argtypes = (wintypes.HWND,)
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.SetForegroundWindow.argtypes = (wintypes.HWND,)
    user32.ShowWindow.argtypes = (wintypes.HWND, integer)
    user32.GetWindowRect.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.RECT))
    user32.GetClassNameW.argtypes = (wintypes.HWND, wintypes.LPWSTR, integer)
    user32.MonitorFromWindow.argtypes = (wintypes.HWND, wintypes.DWORD)
    user32.MonitorFromWindow.restype = handle
    user32.GetMonitorInfoW.argtypes = (handle, ctypes.POINTER(_MonitorInfo))
    user32.UpdateLayeredWindow.argtypes = (
        wintypes.HWND,
        handle,
        ctypes.POINTER(wintypes.POINT),
        ctypes.POINTER(wintypes.SIZE),
        handle,
        ctypes.POINTER(wintypes.POINT),
        wintypes.DWORD,
        ctypes.POINTER(_BlendFunction),
        wintypes.DWORD,
    )
    gdi32.CreateCompatibleDC.argtypes = (handle,)
    gdi32.CreateCompatibleDC.restype = handle
    gdi32.CreateDIBSection.argtypes = (
        handle,
        ctypes.POINTER(_BitmapInfoHeader),
        wintypes.UINT,
        ctypes.POINTER(ctypes.c_void_p),
        handle,
        wintypes.DWORD,
    )
    gdi32.CreateDIBSection.restype = handle
    gdi32.SelectObject.argtypes = (handle, handle)
    gdi32.SelectObject.restype = handle
    gdi32.DeleteObject.argtypes = (handle,)
    gdi32.DeleteDC.argtypes = (handle,)
    return user32, gdi32


_user32: Any
_gdi32: Any
_user32, _gdi32 = _libraries() if sys.platform == "win32" else (None, None)


class _Canvas:
    """A 32-bit picture Windows and Pillow can both use."""

    def __init__(self, width: int, height: int) -> None:
        self.width, self.height = width, height
        self._old: Any = None
        screen = _user32.GetDC(None)
        self.dc = _gdi32.CreateCompatibleDC(screen)
        _user32.ReleaseDC(None, screen)
        header = _BitmapInfoHeader(ctypes.sizeof(_BitmapInfoHeader), width, -height, 1, 32)
        self._bits = ctypes.c_void_p()
        self._bitmap = _gdi32.CreateDIBSection(
            self.dc, ctypes.byref(header), 0, ctypes.byref(self._bits), None, 0
        )
        if not self._bitmap or not self._bits.value:
            _gdi32.DeleteDC(self.dc)
            raise OSError("could not create the picture for the island")
        self._old = _gdi32.SelectObject(self.dc, self._bitmap)

    @property
    def address(self) -> int:
        return int(self._bits.value or 0)

    def write(self, picture: Image.Image) -> None:
        data = picture.tobytes("raw", "BGRa")
        ctypes.memmove(self._bits, data, len(data))

    def read(self) -> Image.Image:
        raw = ctypes.string_at(self._bits, self.width * self.height * 4)
        return Image.frombuffer("RGB", (self.width, self.height), raw, "raw", "BGRX", 0, 1).copy()

    def close(self) -> None:
        _gdi32.SelectObject(self.dc, self._old)
        _gdi32.DeleteObject(self._bitmap)
        _gdi32.DeleteDC(self.dc)


def animations_on() -> bool:
    """Windows Settings > Accessibility > Visual effects > Animation effects."""
    on = wintypes.BOOL(True)
    _user32.SystemParametersInfoW(_CLIENT_AREA_ANIMATION, 0, ctypes.byref(on), 0)
    return bool(on.value)


def leave_out_of_pictures(hwnd: int) -> None:
    """Neither the phone nor the AI sees this window. Before version 2004 Windows 10 would
    show a black box in its place, so there it stays in the pictures."""
    if sys.platform == "win32" and sys.getwindowsversion().build >= 19041:
        _user32.SetWindowDisplayAffinity(hwnd, _EXCLUDE_FROM_CAPTURE)


def full_screen_app_in_front() -> bool:
    """A game, film or presentation covers the whole main screen."""
    front = _user32.GetForegroundWindow()
    if not front:
        return False
    name = ctypes.create_unicode_buffer(64)
    _user32.GetClassNameW(front, name, 64)
    if name.value in ("Progman", "WorkerW"):  # the desktop itself
        return False
    info = _MonitorInfo(ctypes.sizeof(_MonitorInfo))
    _user32.GetMonitorInfoW(_user32.MonitorFromWindow(front, 2), ctypes.byref(info))
    r, m = wintypes.RECT(), info.monitor
    _user32.GetWindowRect(front, ctypes.byref(r))
    covers = (r.left, r.top, r.right, r.bottom) == (m.left, m.top, m.right, m.bottom)
    return covers and bool(info.flags & 1)


class IslandWindow:
    def __init__(
        self,
        root: tk.Misc,
        status: Callable[[], dict[str, Any] | None],
        on_open: Callable[[], None],
        away: Callable[[Mode], bool] = lambda _mode: False,
        loudness: Callable[[], float | None] = lambda: None,
    ) -> None:
        self._status, self._on_open = status, on_open
        self._away = away  # it is the JARVIS window now (water_door.py)
        self._loudness = loudness  # of the voice, when this PC itself listens
        self._drawn: Callable[[], None] | None = None  # call this after the next picture
        self._island = Island()
        self._mode: Mode = "idle"
        self._look = LOOKS["idle"]
        self._read_at = 0.0
        self._flow, self._clock = 3.0, 5.0
        self._voice = self._busy = 0.0
        self._stir = Stir()
        self._picture: Future[Image.Image] | None = None  # being drawn
        self._last = time.monotonic()
        self._shown = True
        self._through_until = 0.0
        self._refused = 0  # so many times in a row Windows did not take the picture
        self._again_at = 0.0
        self._job: str | None = None
        self._across = Spring(SMALL)
        self.x = self.y = 0
        self._open(root)
        self.tick()

    # --- window ------------------------------------------------------------------
    top: Any

    def _open(self, root: tk.Misc) -> None:
        self.top = tk.Toplevel(root)
        self.top.withdraw()
        self.top.overrideredirect(True)
        self.top.title("")  # nothing to find by name
        self.top.configure(bg="#0c0d0f")  # Tk's own is white
        self.top.update_idletasks()
        self.hwnd = int(self.top.wm_frame(), 16)
        self.scale = self._scale_now()
        self.size = (round(SIDE * self.scale), round(SIDE * self.scale))
        self._canvas = _Canvas(*self.size)
        self.x = self._middle()
        self.top.geometry(f"{self.size[0]}x{self.size[1]}+{self.x}+{self.y}")
        self._style()  # before it shows: else Windows paints a dark box first
        self._appear()
        self.top.update_idletasks()
        self.hwnd = int(self.top.wm_frame(), 16)
        self._style()
        leave_out_of_pictures(self.hwnd)
        self.top.bind("<Motion>", self._motion)
        self.top.bind("<ButtonRelease-1>", self._release)

    def _shut(self) -> None:
        self.top.destroy()
        self._canvas.close()

    def _appear(self) -> None:
        self.top.deiconify()
        self._style()

    def _vanish(self) -> None:
        self.top.withdraw()

    def _to_top(self) -> None:
        """Other always-on-top windows may have covered it."""
        _user32.SetWindowPos(self.hwnd, -1, 0, 0, 0, 0, _NOMOVE_NOSIZE_NOACTIVATE)

    def _covered(self) -> bool:
        return full_screen_app_in_front()

    def _moves(self) -> bool:
        return animations_on()

    def _scale_now(self) -> float:
        return max(1.0, float(_user32.GetDpiForWindow(self.hwnd)) / 96)

    def _events(self) -> None:
        """What the mouse did, where Tk does not say it by itself."""

    def _style(self, through: bool = False) -> None:
        style = _user32.GetWindowLongW(self.hwnd, _GWL_EXSTYLE)
        style |= _LAYERED | _TOOLWINDOW | _NOACTIVATE
        style = style | _TRANSPARENT if through else style & ~_TRANSPARENT
        _user32.SetWindowLongW(self.hwnd, _GWL_EXSTYLE, ctypes.c_long(style).value)

    @property
    def works(self) -> bool:
        """Windows shows it. One refused picture happens: the screen was just locked."""
        return self._refused < 3

    def _fit(self) -> None:
        """Another screen, or another size of everything on it."""
        scale = self._scale_now()
        if scale == self.scale:
            return
        side = round(SIDE * scale)
        canvas = _Canvas(side, side)
        self._canvas.close()
        self._canvas, self.scale, self.size, self._picture = canvas, scale, (side, side), None
        self.x = self._middle()
        self.top.geometry(f"{side}x{side}+{self.x}+{self.y}")

    def _middle(self) -> int:
        return int(self.top.winfo_screenwidth() - self.size[0]) // 2

    def let_through(self, x: int, y: int) -> None:
        """JARVIS is about to use the mouse here: it means what is underneath.

        The bar is not in the AI's picture, so the AI cannot know it is in the way.
        Called from the agent's thread.
        """
        if self.x <= x < self.x + self.size[0] and self.y <= y < self.y + self.size[1]:
            self._through_until = time.monotonic() + THROUGH_SECONDS
            self._style(through=True)

    def close(self) -> None:
        if self._job is not None:
            self.top.after_cancel(self._job)
        self._shut()

    @property
    def place(self) -> tuple[float, float, float]:
        """Its middle on the screen and its radius, in pixels."""
        x, y, radius = self._ball
        return self.x + x * self.scale, self.y + y * self.scale, radius * self.scale

    @property
    def home(self) -> tuple[float, float, float]:
        """The same for the ball at rest, wherever it is now."""
        return (
            self._middle() + SIDE / 2 * self.scale,
            (TOP + SMALL / 2) * self.scale,
            (SMALL / 2 * self.scale),
        )

    @property
    def water(self) -> tuple[Look, float, float]:
        """Its colours, how far it has flowed and its clock."""
        return self._look, self._flow, self._clock

    def leave(self) -> None:
        """Out of sight at once; ``away`` keeps it there."""
        self._shown = False
        self._vanish()

    def arrive(self, flow: float, clock: float, drawn: Callable[[], None]) -> None:
        """Back at rest at the top, with this water. ``drawn`` once it can be seen."""
        self._flow, self._clock, self._drawn = flow, clock, drawn
        self._across = Spring(SMALL)
        self._look = LOOKS["idle"] if self._mode == "idle" else self._look
        self._picture, self._read_at, self._shown = None, 0.0, False
        if self._job is not None:
            self.top.after_cancel(self._job)
        self.tick()
        if not self._shown:  # a film fills the screen
            self._tell()

    def _tell(self) -> None:
        if self._drawn is not None:
            told, self._drawn = self._drawn, None
            told()

    # --- mouse -------------------------------------------------------------------
    @property
    def _ball(self) -> tuple[float, float, float]:
        """Its middle in the window and its radius, in units."""
        radius = max(8.0, self._across.value / 2)
        return SIDE / 2, TOP + radius, radius

    def _pointer_here(self) -> bool:
        """The mouse is on the ball itself, not on the clear space around it."""
        px, py = self.top.winfo_pointerxy()
        x, y, radius = self._ball
        far = math.hypot((px - self.x) / self.scale - x, (py - self.y) / self.scale - y)
        return far <= radius

    def _motion(self, e: Any) -> None:
        x, y, radius = self._ball
        self._stir.move((e.x / self.scale - x) / radius, (e.y / self.scale - y) / radius)
        self.top.configure(cursor="hand2")

    def _release(self, _e: Any) -> None:
        if self._pointer_here():  # else: let go somewhere else, changed their mind
            self._on_open()

    # --- drawing -----------------------------------------------------------------
    def tick(self) -> None:
        now = time.monotonic()
        dt, self._last = min(0.25, now - self._last), now
        try:
            wait = self._frame(now, dt)
        except tk.TclError:  # the window is closing
            return
        except Exception:
            log.exception("the island could not be drawn")
            wait = 2000
        self._job = self.top.after(wait, self.tick)

    def _frame(self, now: float, dt: float) -> int:
        self._events()
        if self._through_until and now > self._through_until:
            self._through_until = 0.0
            self._style()
        if now - self._read_at >= STATUS_SECONDS:
            self._read_at = now
            self._mode = self._island.mode(self._status(), now)
            shown = self._mode in ("working", "waiting") or not self._covered()
            shown = shown and not self._away(self._mode) and now >= self._again_at
            if shown != self._shown:
                self._shown = shown
                if shown:
                    self._appear()
                else:
                    self._vanish()
            self._fit()
            self.x = self._middle()  # the display may have changed
            if shown:
                self._to_top()
        if not self._shown:
            return round(STATUS_SECONDS * 1000)
        if self._picture is not None:
            if not self._picture.done():
                self._last -= dt  # that time still has to pass
                return 6
            done, self._picture = self._picture, None
            self._put(done.result())

        mode, moving = self._mode, self._moves()
        self._across.target = SMALL if mode == "idle" else LARGE
        heard = self._loudness() if mode == "listening" else 0.0
        speak = murmur(self._clock) if heard is None else heard
        works = 1.0 if mode in ("working", "thinking") else 0.0
        if moving:
            self._across.step(dt)
            soon = min(1.0, dt * 6)
            self._look = _blend(self._look, LOOKS[mode], soon)
            self._voice += (speak - self._voice) * soon
            self._busy += (works - self._busy) * soon
            self._flow += self._look.pace * dt
            self._clock += dt
            self._stir.step(dt)
        else:
            self._across.jump()
            self._look = LOOKS[mode]
            self._voice = self._busy = 0.0
            self._stir = Stir()
        if mode == "idle" and self._clock > 6 * 3600:  # large numbers would move in steps
            self._flow, self._clock = 3.0, 5.0
        x, y, radius = self._ball
        scene = Scene(
            self.scale,
            (x, y),
            radius,
            self._look,
            self._flow,
            self._clock,
            self._voice,
            self._busy,
            self._stir.touch,
            self._stir.pull,
        )
        self._picture = studio().ask(draw, scene)
        if not moving:
            return STILL_MS
        if not self._stir.calm:
            return STIRRED_MS
        calm = mode == "idle" and self._across.settled
        return studio().at_rest(IDLE_MS) if calm else ACTIVE_MS

    def _put(self, picture: Image.Image) -> None:
        self._canvas.write(picture)
        if not self._hand_over():
            # The window lost its transparency: take it off and put it on again.
            style = _user32.GetWindowLongW(self.hwnd, _GWL_EXSTYLE) & ~_LAYERED
            _user32.SetWindowLongW(self.hwnd, _GWL_EXSTYLE, ctypes.c_long(style).value)
            self._style()
            if not self._hand_over():  # no ball is better than a box without a picture
                if not self._refused:
                    log.error("Windows does not take the pictures of the ball")
                self._refused += 1
                self._again_at, self._shown = time.monotonic() + REFUSED_SECONDS, False
                self.top.withdraw()
                self._tell()
                return
        self._refused = 0
        self._tell()

    def _hand_over(self) -> bool:
        blend = _BlendFunction(0, 0, 255, 1)
        return bool(
            _user32.UpdateLayeredWindow(
                self.hwnd,
                None,
                ctypes.byref(wintypes.POINT(self.x, self.y)),
                ctypes.byref(wintypes.SIZE(*self.size)),
                self._canvas.dc,
                ctypes.byref(wintypes.POINT(0, 0)),
                0,
                ctypes.byref(blend),
                _ULW_ALPHA,
            )
        )


def _blend(a: Look, b: Look, by: float) -> Look:
    """One step from look ``a`` towards ``b``."""
    if a == b or by >= 1:
        return b

    def mix(x: float, y: float) -> float:
        return x + (y - x) * by

    def colour(x: RGB, y: RGB) -> RGB:
        r, g, blue = (round(mix(p, q)) for p, q in zip(x, y, strict=True))
        return r, g, blue

    mixed = Look(
        colour(a.lit, b.lit),
        colour(a.deep, b.deep),
        mix(a.pace, b.pace),
        asks=b.asks,
    )
    now, then = mixed.lit + mixed.deep, b.lit + b.deep
    return b if max(abs(p - q) for p, q in zip(now, then, strict=True)) < 6 else mixed
