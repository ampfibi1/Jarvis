"""The water ball and the note under it on Linux with X11.

Unlike on Windows they are in pictures of the screen: X11 cannot leave a window out.
"""

from __future__ import annotations

import time
import tkinter as tk
from types import SimpleNamespace
from typing import Any

from PIL import Image

from jarvis_desktop.island import LARGE, SIDE, TOP
from jarvis_desktop.island_window import THROUGH_SECONDS, IslandWindow
from jarvis_desktop.note_window import GAP, WIDTH, NoteWindow
from jarvis_desktop.overlay_x11 import Area, Overlay, animations_on
from jarvis_desktop.window_kit import px


class X11Island(IslandWindow):  # pragma: no cover - needs a real X server
    def _open(self, root: tk.Misc) -> None:
        self.top = root  # only its clock
        self._overlay = Overlay()
        self.scale = self._scale_now()
        self.size = (round(SIDE * self.scale), round(SIDE * self.scale))
        self._through = False
        self._clicks: list[Area] | None = None
        try:
            self._overlay.open((self._middle(), self.y, *self.size))
        except BaseException:
            self._overlay.close()
            raise
        self._style()
        self._overlay.show()

    def _shut(self) -> None:
        self._overlay.close()

    def _appear(self) -> None:
        self._overlay.show()

    def _vanish(self) -> None:
        self._overlay.hide()

    def _to_top(self) -> None:
        self._overlay.to_top(self.x, self.y)

    def _covered(self) -> bool:
        return self._overlay.full_screen_app_in_front()

    def _moves(self) -> bool:
        return animations_on()

    def _scale_now(self) -> float:
        return px(100) / 100

    def _middle(self) -> int:
        left, self.y, width, _height = self._overlay.area()
        return left + (width - self.size[0]) // 2

    def _pointer_here(self) -> bool:
        return True  # only the ball itself takes clicks

    def _events(self) -> None:
        self._overlay.events(
            lambda x, y: self._motion(SimpleNamespace(x=x, y=y)), lambda: self._release(None)
        )

    def _motion(self, e: SimpleNamespace) -> None:
        x, y, radius = self._ball
        self._stir.move((e.x / self.scale - x) / radius, (e.y / self.scale - y) / radius)

    def _style(self, through: bool = False) -> None:
        """Only the ball takes clicks, not the clear space around it."""
        self._through = through
        x, y, radius = (v * self.scale for v in self._ball)
        clicks: list[Area] = []
        for top in range(round(y - radius), round(y + radius), 2):
            half = round(max(0.0, radius**2 - (top + 1 - y) ** 2) ** 0.5)
            if half and not through:
                clicks.append((round(x) - half, top, half * 2, 2))
        if clicks != self._clicks:
            self._clicks = clicks
            self._overlay.takes_clicks(clicks)

    def _put(self, picture: Image.Image) -> None:
        self._overlay.put(picture)
        self._style(self._through)  # the ball may have another size now
        self._tell()


class X11Note(NoteWindow):  # pragma: no cover - needs a real X server
    _overlay: Any = None

    def _style(self) -> None:
        self._overlay = self._overlay or Overlay()
        self.top.update_idletasks()
        self.hwnd = int(self.top.wm_frame(), 16)

    def let_through(self, x: int, y: int) -> None:
        if self._shown and self._overlay and self._overlay.hide_at_once(self.hwnd, x, y):
            self._through_until = time.monotonic() + THROUGH_SECONDS

    def _appear(self) -> None:
        self.top.withdraw()  # else Tk does not know that let_through hid it
        self.top.deiconify()
        self._style()
        x, y = self._place()
        self._overlay.move(self.hwnd, x, y)  # Tk forgets the place of what it hides

    def _to_top(self) -> None:
        self.top.lift()

    def _remember_front(self) -> None:
        """A click on the note leaves the program in front where it is."""

    def _back_to_front(self) -> None:
        """See above."""

    def _place(self) -> tuple[int, int]:
        left, top, width, _height = self._overlay.area()
        return left + (width - px(WIDTH)) // 2, top + px(TOP + LARGE + GAP)

    def close(self) -> None:
        super().close()
        if self._overlay is not None:
            self._overlay.close()
