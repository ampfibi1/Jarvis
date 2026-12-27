"""The water ball and the note under it on a Mac. Both are left out of pictures of the screen."""

from __future__ import annotations

import time
import tkinter as tk
from tkinter import ttk
from typing import Any

from PIL import Image

from jarvis_desktop import overlay_mac
from jarvis_desktop.island import LARGE, SIDE, TOP
from jarvis_desktop.island_window import THROUGH_SECONDS, IslandWindow
from jarvis_desktop.note_window import GAP, WIDTH, NoteWindow
from jarvis_desktop.window_kit import px


class MacIsland(IslandWindow):  # pragma: no cover - needs a real Mac
    """Places are in points, pictures in pixels: ``scale`` says how many a point has."""

    def _open(self, root: tk.Misc) -> None:
        self.top = root  # only its clock
        self._overlay = overlay_mac.Overlay()
        self._through = False
        self._overlay.open(SIDE, SIDE)
        self.scale = self._scale_now()
        self.size = (SIDE, SIDE)
        self.x = self._middle()
        self._overlay.move(self.x, self.y)
        self._overlay.show()

    def _shut(self) -> None:
        self._overlay.close()

    def _appear(self) -> None:
        self._overlay.show()

    def _vanish(self) -> None:
        self._overlay.hide()

    def _to_top(self) -> None:
        self._overlay.move(self.x, self.y)
        self._overlay.show()

    def _covered(self) -> bool:
        return overlay_mac.full_screen_app_in_front()

    def _moves(self) -> bool:
        return overlay_mac.animations_on()

    def _scale_now(self) -> float:
        return self._overlay.scale()

    def _fit(self) -> None:
        self.scale = self._scale_now()

    def _middle(self) -> int:
        left, self.y, width, _height = self._overlay.area()
        return left + (width - SIDE) // 2

    @property
    def place(self) -> tuple[float, float, float]:
        x, y, radius = self._ball
        return self.x + x, self.y + y, radius

    def _events(self) -> None:
        x, y, radius = self._ball
        while self._overlay.events:
            kind, at, down = self._overlay.events.popleft()
            if kind == "move":
                self._stir.move((at - x) / radius, (down - y) / radius)
            elif kind == "click" and (at - x) ** 2 + (down - y) ** 2 <= radius**2:
                self._on_open()

    def _style(self, through: bool = False) -> None:
        if through != self._through:
            self._through = through
            overlay_mac.in_window_thread(lambda: self._overlay.takes_clicks(not through))

    def _put(self, picture: Image.Image) -> None:
        self._overlay.put(picture, self.scale)
        self._tell()


class MacNote(NoteWindow):  # pragma: no cover - needs a real Mac
    """Tk draws it, and a see-through window over it takes the clicks (``stay_behind``).

    Tk brings the whole program to the front with every window that it shows: the person
    would lose the keys in the middle of a word. So the note is shown once, when JARVIS
    starts, and from then on it is only visible or invisible."""

    _native: Any = None
    _cover: overlay_mac.Overlay | None = None
    _under_mouse: ttk.Button | None = None

    def _style(self) -> None:
        if self._cover is None:
            self._cover = overlay_mac.Overlay()
            self._cover.open(px(WIDTH), px(WIDTH))
        if self._native is None:
            self.top.tk.call(
                "::tk::unsupported::MacWindowStyle", "style", self.top, "help", "noActivates"
            )
            self.top.attributes("-alpha", 0.0)
            self.top.deiconify()
            self.top.update_idletasks()
            self._native = overlay_mac.native(self.top)
        if self._native is not None:
            overlay_mac.stay_behind(self._native)
            self.hwnd = int(self._native.windowNumber())

    def let_through(self, x: int, y: int) -> None:
        if not self._shown or self._native is None:
            return
        left, top = self._place()
        if left <= x < left + px(WIDTH) and top <= y < top + self._high:
            self._through_until = time.monotonic() + THROUGH_SECONDS
            overlay_mac.in_window_thread(lambda: self._takes_clicks(False))

    def _takes_clicks(self, on: bool) -> None:
        if self._cover is not None:
            self._cover.takes_clicks(on)

    def _appear(self) -> None:
        self._style()
        self.top.attributes("-alpha", 1.0)
        self._takes_clicks(True)  # also where it is see-through
        self.top.after_idle(self._events)

    def _to_top(self) -> None:
        self._high = self.top.winfo_reqheight()
        if self._native is None or self._cover is None:
            return
        self._cover.resize(px(WIDTH), self._high)
        self._cover.move(*self._place())
        self._cover.show()

    def _hide(self) -> None:
        if not self._shown:
            return
        self._shown = False
        self.top.attributes("-alpha", 0.0)
        if self._cover is not None:
            self._cover.hide()
            self._cover.events.clear()

    def close(self) -> None:
        if self._cover is not None:
            self._cover.close()
            self._cover = None
        super().close()

    def _events(self) -> None:
        if not self._shown or self._cover is None or self._through_until:
            return  # _appear starts it again
        while self._shown and self._cover.events:
            kind, x, y = self._cover.events.popleft()
            button = self._button_at(self.top, int(x), int(y))
            if button is not self._under_mouse:
                for b, now in ((self._under_mouse, "!active"), (button, "active")):
                    if b is not None and b.winfo_exists():
                        b.state([now])
                self._under_mouse = button
            if kind == "click" and button is not None:
                button.invoke()  # does nothing while it is switched off
        self.top.after(30, self._events)

    def _button_at(self, inside: tk.Misc, x: int, y: int) -> ttk.Button | None:
        for w in inside.winfo_children():
            left, top = x - w.winfo_x(), y - w.winfo_y()
            if 0 <= left < w.winfo_width() and 0 <= top < w.winfo_height():
                return w if isinstance(w, ttk.Button) else self._button_at(w, left, top)
        return None

    def _remember_front(self) -> None:
        """A click on the note leaves the program in front where it is."""

    def _back_to_front(self) -> None:
        """See above."""

    def _place(self) -> tuple[int, int]:
        left, top, width, _height = overlay_mac.Overlay.area()
        return left + (width - px(WIDTH)) // 2, top + px(TOP + LARGE + GAP)
