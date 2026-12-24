"""Puts the water bar on the Windows desktop.

A layered window (per-pixel transparency) owned by the JARVIS window's thread. It
never takes the keyboard focus, is not in the taskbar, and is left out of screen
pictures, so neither the AI nor the phone sees it.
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

from PIL import Image

from jarvis_desktop.island import (
    LEFT,
    LOOKS,
    MAX_OPEN,
    MAX_SIZE,
    OPEN_HEIGHT,
    REST,
    RGB,
    RIGHT,
    STOP_SIZE,
    TOP,
    Island,
    Look,
    Spring,
    View,
    open_width,
)
from jarvis_desktop.water import Body, Scene, Water, draw, lettering, shape_values, studio

log = logging.getLogger(__name__)

TOP_GAP = 0  # from the edge of the screen
IDLE_MS, ACTIVE_MS = 60, 28  # about 16 and 32 pictures a second
STILL_MS = 250  # when Windows animations are switched off
STATUS_SECONDS = 0.2
THROUGH_SECONDS = 0.4
DRAG_PIXELS = 6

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
    user32.GetWindowRect.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.RECT))
    user32.GetClassNameW.argtypes = (wintypes.HWND, wintypes.LPWSTR, integer)
    user32.MonitorFromWindow.argtypes = (wintypes.HWND, wintypes.DWORD)
    user32.MonitorFromWindow.restype = handle
    user32.GetMonitorInfoW.argtypes = (handle, ctypes.POINTER(_MonitorInfo))
    user32.DrawTextW.argtypes = (
        handle,
        wintypes.LPCWSTR,
        integer,
        ctypes.POINTER(wintypes.RECT),
        wintypes.UINT,
    )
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
    gdi32.CreateFontW.argtypes = (*[integer] * 5, *[wintypes.DWORD] * 8, wintypes.LPCWSTR)
    gdi32.CreateFontW.restype = handle
    gdi32.SetTextColor.argtypes = (handle, wintypes.DWORD)
    gdi32.SetBkMode.argtypes = (handle, integer)
    return user32, gdi32


_user32, _gdi32 = _libraries()


class _Canvas:
    """A 32-bit picture Windows and Pillow can both use."""

    def __init__(self, width: int, height: int) -> None:
        self.width, self.height = width, height
        screen = _user32.GetDC(None)
        self.dc = _gdi32.CreateCompatibleDC(screen)
        _user32.ReleaseDC(None, screen)
        header = _BitmapInfoHeader(ctypes.sizeof(_BitmapInfoHeader), width, -height, 1, 32)
        self._bits = ctypes.c_void_p()
        self._bitmap = _gdi32.CreateDIBSection(
            self.dc, ctypes.byref(header), 0, ctypes.byref(self._bits), None, 0
        )
        if not self._bitmap or not self._bits.value:
            raise OSError("could not create the picture for the water bar")
        self._old = _gdi32.SelectObject(self.dc, self._bitmap)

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


def text_mask(text: str, scale: float, max_width: int) -> Image.Image:
    """One line of text as a mask, drawn by Windows so that every script works.

    Pillow would need the right font for each language; Windows finds it itself.
    """
    single_line, vcenter, end_ellipsis, no_prefix, measure = 0x20, 0x4, 0x8000, 0x800, 0x400
    height = round(OPEN_HEIGHT * scale)
    canvas = _Canvas(max_width, height)
    font = _gdi32.CreateFontW(-round(14 * scale), 0, 0, 0, 600, 0, 0, 0, 1, 0, 0, 4, 0, "Segoe UI")
    old = _gdi32.SelectObject(canvas.dc, font)
    try:
        _gdi32.SetTextColor(canvas.dc, 0x00FFFFFF)
        _gdi32.SetBkMode(canvas.dc, 1)
        line = " ".join(text.split())[:200]
        box = wintypes.RECT(0, 0, max_width, height)
        _user32.DrawTextW(canvas.dc, line, -1, ctypes.byref(box), single_line | no_prefix | measure)
        width = max(1, min(max_width, box.right + 1))
        box = wintypes.RECT(0, 0, width, height)
        flags = single_line | no_prefix | vcenter | end_ellipsis
        _user32.DrawTextW(canvas.dc, line, -1, ctypes.byref(box), flags)
        return canvas.read().convert("L").crop((0, 0, width, height))
    finally:
        _gdi32.SelectObject(canvas.dc, old)
        _gdi32.DeleteObject(font)
        canvas.close()


def animations_on() -> bool:
    """Windows Settings > Accessibility > Visual effects > Animation effects."""
    on = wintypes.BOOL(True)
    _user32.SystemParametersInfoW(_CLIENT_AREA_ANIMATION, 0, ctypes.byref(on), 0)
    return bool(on.value)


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
        on_stop: Callable[[], None],
        *,
        place: float = 0.5,
        on_place: Callable[[float], None] = lambda _p: None,
        hello: str = "",
    ) -> None:
        self._status, self._on_open, self._on_stop = status, on_open, on_stop
        self._on_place, self._place = on_place, place
        self._island = Island(hello)
        self._view = View("idle")
        self._look = LOOKS["idle"]
        self._read_at = 0.0
        self._flow = 0.0
        self._water = Water()
        self._picture: Future[Image.Image] | None = None  # being drawn
        self._was_x, self._was_speed = 0, 0.0  # to slosh when the bar is dragged
        self._pointer_x: int | None = None
        self._last = time.monotonic()
        self._hover = self._stop_hot = False
        self._shown = True
        self._through_until = 0.0
        self._drag: tuple[int, int, int] | None = None  # pointer x, y and window x
        self._dragged = False
        self._mask: tuple[str, Image.Image, Image.Image] | None = None  # words, shape, letters
        self._job: str | None = None

        self.top = tk.Toplevel(root)
        self.top.withdraw()
        self.top.overrideredirect(True)
        self.top.title("")  # nothing to find by name
        self.top.update_idletasks()
        self.hwnd = int(self.top.wm_frame(), 16)
        self.scale = max(1.0, _user32.GetDpiForWindow(self.hwnd) / 96)
        self.size = (round(MAX_SIZE[0] * self.scale), round(MAX_SIZE[1] * self.scale))
        self._canvas = _Canvas(*self.size)
        self._w, self._h = Spring(REST[0]), Spring(REST[1])
        self.x = self._x_for(place)
        self._was_x = self.x
        self.y = round(TOP_GAP * self.scale)
        self.top.geometry(f"{self.size[0]}x{self.size[1]}+{self.x}+{self.y}")
        self.top.deiconify()
        self.top.update_idletasks()
        self.hwnd = int(self.top.wm_frame(), 16)
        self._style()
        _user32.SetWindowDisplayAffinity(self.hwnd, _EXCLUDE_FROM_CAPTURE)
        self.top.bind("<Enter>", lambda _e: self._set_hover(True))
        self.top.bind("<Leave>", lambda _e: self._set_hover(False))
        self.top.bind("<Motion>", self._motion)
        self.top.bind("<ButtonPress-1>", self._press)
        self.top.bind("<B1-Motion>", self._move)
        self.top.bind("<ButtonRelease-1>", self._release)
        self.tick()

    # --- window ------------------------------------------------------------------
    def _style(self, through: bool = False) -> None:
        style = _user32.GetWindowLongW(self.hwnd, _GWL_EXSTYLE)
        style |= _LAYERED | _TOOLWINDOW | _NOACTIVATE
        style = style | _TRANSPARENT if through else style & ~_TRANSPARENT
        _user32.SetWindowLongW(self.hwnd, _GWL_EXSTYLE, ctypes.c_long(style).value)

    def _x_for(self, place: float) -> int:
        room = int(self.top.winfo_screenwidth()) - self.size[0]
        return int(room * min(1.0, max(0.0, place)))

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
        self.top.destroy()
        self._canvas.close()

    # --- mouse -------------------------------------------------------------------
    def _set_hover(self, on: bool) -> None:
        self._hover = on
        if not on:
            self._stop_hot = False
            self._pointer_x = None

    @property
    def _body(self) -> Body:
        """Where the water is in the window, in units."""
        w, h = max(40.0, self._w.value), max(8.0, self._h.value)
        return MAX_SIZE[0] / 2, TOP + h / 2, w / 2, h / 2

    def _pointer_here(self) -> bool:
        """The mouse is on the water itself, not on the clear space around it."""
        x, y = self.top.winfo_pointerxy()
        left, top, half, thick = self._body
        side = abs((x - self.x) / self.scale - left)
        return bool(side <= half and abs((y - self.y) / self.scale - top) <= thick * 1.6)

    def _stop_spot(self) -> tuple[float, float]:
        x, y, half, _thick = self._body
        return x + half - RIGHT, y

    def _on_stop_button(self, x: int, y: int) -> bool:
        if not self._view.stop:
            return False
        to_x, to_y = self._stop_spot()
        # A little larger than it looks.
        near = STOP_SIZE * 0.8
        return bool(abs(x / self.scale - to_x) <= near and abs(y / self.scale - to_y) <= near)

    def _motion(self, e: Any) -> None:
        self._stop_hot = self._on_stop_button(e.x, e.y)
        if self._pointer_x is not None and self._drag is None:
            # The water parts where the mouse goes through it.
            at = 0.5 + (e.x - self.size[0] / 2) / (self._w.value * self.scale)
            at, moved = min(1.0, max(0.0, at)), (e.x - self._pointer_x) / (24 * self.scale)
            self._water.poke(at, 1.6 * min(1.0, abs(moved)))
            if abs(moved) > 0.8 and len(self._water.drops) < 4:
                self._water.splash(self._body, at, 0.7, min(1.0, max(-1.0, moved)))
        self._pointer_x = e.x
        self.top.configure(cursor="hand2")

    def _press(self, e: Any) -> None:
        self._drag, self._dragged = (e.x_root, e.y_root, self.x), False

    def _move(self, e: Any) -> None:
        if self._drag is None:
            return
        by = e.x_root - self._drag[0]
        if self._dragged or abs(by) > DRAG_PIXELS * self.scale:
            self._dragged = True
            room = max(1, int(self.top.winfo_screenwidth()) - self.size[0])
            self.x = min(room, max(0, self._drag[2] + by))
            self._place = self.x / room

    def _release(self, e: Any) -> None:
        if self._drag is None:
            return
        self._drag = None
        if self._dragged:
            self._on_place(round(self._place, 3))
        elif self._on_stop_button(e.x, e.y):
            self._on_stop()
        else:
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
            log.exception("the water bar could not be drawn")
            wait = 2000
        self._job = self.top.after(wait, self.tick)

    def _frame(self, now: float, dt: float) -> int:
        if self._through_until and now > self._through_until:
            self._through_until = 0.0
            self._style()
        if now - self._read_at >= STATUS_SECONDS:
            self._read_at = now
            if self._hover and not self._pointer_here():
                self._set_hover(False)  # Windows does not always say that the mouse left
            before = self._view
            self._view = self._island.view(self._status(), now, self._hover)
            if (before.mode, before.text) != (self._view.mode, self._view.text):
                self._water.pour(self._body)  # news falls into the water
            shown = self._view.mode in ("working", "waiting") or not full_screen_app_in_front()
            if shown != self._shown:
                self._shown = shown
                if shown:
                    self.top.deiconify()
                    self._style()
                else:
                    self.top.withdraw()
            if shown:  # other always-on-top windows may have covered it
                _user32.SetWindowPos(self.hwnd, -1, 0, 0, 0, 0, _NOMOVE_NOSIZE_NOACTIVATE)
        if not self._shown:
            return round(STATUS_SECONDS * 1000)
        if self._picture is not None:
            if not self._picture.done():
                self._last -= dt  # that time still has to pass for the water
                return 6
            done, self._picture = self._picture, None
            self._put(done.result())

        view, moving = self._view, animations_on()
        mask = self._text(view.text)
        if mask is not None:
            self._w.target = open_width(mask[1].width / self.scale, view.stop)
            self._h.target = OPEN_HEIGHT
        else:
            self._w.target, self._h.target = REST
        if moving:
            self._w.step(dt)
            self._h.step(dt)
        else:
            self._w.jump()
            self._h.jump()
        self._look = _blend(self._look, LOOKS[view.mode], min(1.0, dt * 6) if moving else 1.0)
        if moving:
            self._flow += self._look.pace * dt
            speed = (self.x - self._was_x) / self.scale / max(dt, 0.001)
            push = min(40.0, max(-40.0, (speed - self._was_speed) / 14))
            self._was_x, self._was_speed = self.x, speed
            self._water.step(dt, self._body, push, self._look.wild)
        else:
            self._water = Water()  # flat
        self._picture = studio().ask(draw, self._scene(mask, view.stop))
        if not moving:
            return STILL_MS
        settled = self._water.calm and self._w.settled and self._h.settled
        calm = view.mode == "idle" and settled
        return IDLE_MS if calm else ACTIVE_MS

    def _text(self, text: str) -> tuple[str, Image.Image, Image.Image] | None:
        if not text:
            return None
        if self._mask is None or self._mask[0] != text:
            room = MAX_OPEN - LEFT - RIGHT - STOP_SIZE
            mask = text_mask(text, self.scale, round(room * self.scale))
            self._mask = (text, mask, lettering(mask, self.scale))
        return self._mask

    def _scene(self, words: tuple[str, Image.Image, Image.Image] | None, stop: bool) -> Scene:
        # Words appear only when the stream has nearly grown to its height.
        grown = min(1.0, max(0.0, (self._h.value - REST[1]) / (OPEN_HEIGHT - REST[1])))
        alpha = min(1.0, max(0.0, grown * 2.5 - 1.5))
        body, at = self._body, (0.0, 0.0)
        if words is not None:
            wide = words[1].width / self.scale
            room = 2 * body[2] - LEFT - RIGHT - (STOP_SIZE if stop else 0)
            at = (body[0] - body[2] + LEFT + max(0.0, room - wide) / 2, body[1])
        water = shape_values(MAX_SIZE, body, self._look, self._flow, grown)
        return Scene(
            MAX_SIZE,
            self.scale,
            {**water, **self._water.values()},
            words=words[2] if words is not None and alpha > 0 else None,
            words_at=at,
            words_alpha=alpha,
            stop_at=self._stop_spot() if stop and grown > 0.8 else None,
            stop_hot=self._stop_hot,
            flow=self._flow,
        )

    def _put(self, picture: Image.Image) -> None:
        self._canvas.write(picture)
        blend = _BlendFunction(0, 0, 255, 1)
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


def _blend(a: Look, b: Look, by: float) -> Look:
    """One step from look ``a`` towards ``b``."""
    if a == b or by >= 1:
        return b

    def mix(x: float, y: float) -> float:
        return x + (y - x) * by

    def colour(x: RGB, y: RGB) -> RGB:
        r, g, blue = (round(mix(p, q)) for p, q in zip(x, y, strict=True))
        return r, g, blue

    apart = max(abs(p - q) for p, q in zip(a.lit + a.deep, b.lit + b.deep, strict=True))
    if apart < 6 and abs(a.wild - b.wild) < 0.02:
        return b
    return Look(
        colour(a.lit, b.lit), colour(a.deep, b.deep), mix(a.pace, b.pace), mix(a.wild, b.wild)
    )
