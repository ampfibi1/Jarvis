"""A see-through window on Linux with X11, for the water ball and what is under it.

Window managers leave it alone (override-redirect): it is on top, not in the taskbar and
never has the keyboard. Without a compositor nothing can be half see-through; then the X
server cuts the window to the shape of the picture.
"""

from __future__ import annotations

import contextlib
import logging
import shutil
import subprocess
import threading
from collections.abc import Callable, Iterable, Sequence
from functools import cache
from typing import Any

from PIL import Image

log = logging.getLogger(__name__)

_STRIP = 200_000  # bytes of a picture in one request; X servers take 262 140 at least
_SEEN = 128  # so opaque a pixel must be to stay when nothing can be half see-through

Area = tuple[int, int, int, int]  # left, top, width, height


@cache
def animations_on() -> bool:
    """The switch "Animations" of GNOME, Cinnamon and the others that keep it there."""
    ask = shutil.which("gsettings")
    if ask is None:
        return True
    command = [ask, "get", "org.gnome.desktop.interface", "enable-animations"]
    try:
        told = subprocess.run(command, capture_output=True, text=True, timeout=3)  # noqa: S603
    except (OSError, subprocess.TimeoutExpired):
        return True
    return told.stdout.strip() != "false"


def rows_of(mask: Image.Image, every: int = 2) -> list[Area]:
    """The pixels of ``mask`` that are set, as strips ``every`` pixels high."""
    strips = []
    for top in range(0, mask.height, every):
        box = mask.crop((0, top, mask.width, min(top + every, mask.height))).getbbox()
        if box:
            strips.append((box[0], top, box[2] - box[0], every))
    return strips


def main_area(monitors: Iterable[tuple[bool, Area]], work: Area | None, whole: Area) -> Area:
    """Where the ball belongs: the main screen, below a panel at the top."""
    found = sorted(monitors, key=lambda m: not m[0])
    left, top, width, height = found[0][1] if found else whole
    if work and top < work[1] < top + height // 4:
        height -= work[1] - top
        top = work[1]
    return left, top, width, height


class Overlay:  # pragma: no cover - needs a real X server
    """One conversation with the X server; may be used from any thread."""

    def __init__(self) -> None:
        from Xlib import display

        self._display = display.Display()
        self._screen = self._display.screen()
        self._root = self._screen.root
        self._lock = threading.RLock()
        self._window: Any = None
        self._shape: list[Area] | None = None

    # -- about the desktop ----------------------------------------------------
    def _numbers(self, window: Any, name: str) -> Sequence[int]:
        from Xlib import X

        found = window.get_full_property(self._display.get_atom(name), X.AnyPropertyType)
        return list(found.value) if found is not None else []

    def area(self) -> Area:
        whole = (0, 0, self._screen.width_in_pixels, self._screen.height_in_pixels)
        with self._lock:
            monitors = []
            try:
                for m in self._root.xrandr_get_monitors(True).monitors:
                    size = (m.x, m.y, m.width_in_pixels, m.height_in_pixels)
                    monitors.append((bool(m.primary), size))
            except Exception:  # an X server without this part has one screen
                log.debug("no list of monitors")
            work = self._numbers(self._root, "_NET_WORKAREA")
        usable = (work[0], work[1], work[2], work[3]) if len(work) >= 4 else None
        return main_area(monitors, usable, whole)

    def full_screen_app_in_front(self) -> bool:
        """A game, film or presentation covers the screen."""
        from Xlib import error

        with self._lock:
            front = self._numbers(self._root, "_NET_ACTIVE_WINDOW")
            if not front or not front[0]:
                return False
            window = self._display.create_resource_object("window", front[0])
            try:
                states = self._numbers(window, "_NET_WM_STATE")
            except error.XError:  # it closed just now
                return False
            return self._display.get_atom("_NET_WM_STATE_FULLSCREEN") in states

    def _blends(self) -> bool:
        from Xlib import X

        name = f"_NET_WM_CM_S{self._display.get_default_screen()}"
        return bool(self._display.get_selection_owner(self._display.get_atom(name)) != X.NONE)

    # -- the window -----------------------------------------------------------
    def open(self, area: Area) -> None:
        from Xlib import X
        from Xlib.ext import shape

        with self._lock:
            deep = [d for d in self._screen.allowed_depths if d.depth == 32]
            visual = next(
                (v for d in deep for v in d.visuals if v.visual_class == X.TrueColor), None
            )
            if visual is None:
                raise OSError("this X server has no see-through windows")
            colours = self._root.create_colormap(visual.visual_id, X.AllocNone)
            self._window = self._root.create_window(
                *area,
                0,
                32,
                X.InputOutput,
                visual.visual_id,
                background_pixel=0,
                border_pixel=0,
                colormap=colours,
                override_redirect=True,
                event_mask=X.PointerMotionMask | X.ButtonPressMask | X.ButtonReleaseMask,
            )
            self._size = area[2:]
            self._sheet = self._window.create_pixmap(*self._size, 32)
            self._pen = self._window.create_gc()
            if not self._blends():  # until the first picture it would be a black square
                self._shape = []
                self._cut(shape.SK.Bounding, [])
            self._display.sync()

    def show(self) -> None:
        with self._lock:
            self._window.map()
            self._display.sync()

    def hide(self) -> None:
        with self._lock:
            self._window.unmap()
            self._display.sync()

    def to_top(self, left: int, top: int) -> None:
        from Xlib import X

        with self._lock:
            self._window.configure(x=left, y=top, stack_mode=X.Above)
            self._display.flush()

    def put(self, picture: Image.Image) -> None:
        """A picture with transparency, of the size of the window."""
        from Xlib import X
        from Xlib.ext import shape

        width, height = self._size
        data = picture.tobytes("raw", "BGRa")
        each = max(1, _STRIP // (width * 4))
        with self._lock:
            for top in range(0, height, each):
                high = min(each, height - top)
                part = data[top * width * 4 : (top + high) * width * 4]
                self._sheet.put_image(self._pen, 0, top, width, high, X.ZPixmap, 32, 0, part)
            alpha = picture.split()[3]  # its name is "a" when the colours are premultiplied
            wanted = None
            if not self._blends():
                wanted = rows_of(alpha.point(lambda a: 255 if a >= _SEEN else 0), 1)
            if wanted != self._shape:
                self._shape = wanted
                if wanted is None:
                    self._window.shape_mask(shape.SO.Set, shape.SK.Bounding, 0, 0, X.NONE)
                else:
                    self._cut(shape.SK.Bounding, wanted)
            self._window.copy_area(self._pen, self._sheet, 0, 0, width, height, 0, 0)
            self._display.flush()

    def _cut(self, kind: int, areas: list[Area]) -> None:
        from Xlib.ext import shape

        boxes = [{"x": x, "y": y, "width": w, "height": h} for x, y, w, h in areas]
        self._window.shape_rectangles(shape.SO.Set, kind, 0, 0, 0, boxes)

    def takes_clicks(self, areas: list[Area]) -> None:
        """Everywhere else the mouse means what is underneath. Counts when this returns."""
        with self._lock:
            self._cut(2, areas)  # ShapeInput
            self._display.sync()

    def events(self, moved: Callable[[int, int], None], clicked: Callable[[], None]) -> None:
        from Xlib import X

        found = []
        with self._lock:
            while self._display.pending_events():
                found.append(self._display.next_event())
        for e in found:
            if e.type == X.MotionNotify:
                moved(e.event_x, e.event_y)
            elif e.type == X.ButtonRelease and e.detail == 1:
                clicked()

    # -- windows of Tk --------------------------------------------------------
    def _outer(self, window: int) -> Any:
        """Tk puts its window into another one, and only knows the inner one."""
        it = self._display.create_resource_object("window", window)
        while (outer := it.query_tree().parent) and outer != self._root:
            it = outer
        return it

    def move(self, window: int, left: int, top: int) -> None:
        from Xlib import error

        with self._lock, contextlib.suppress(error.XError):
            self._outer(window).configure(x=left, y=top)
            self._display.sync()

    def hide_at_once(self, window: int, x: int, y: int) -> bool:
        """Takes that window off the screen if it is at this place."""
        from Xlib import error

        with self._lock:
            try:
                it = self._outer(window)
                size, at = it.get_geometry(), self._root.translate_coords(it, 0, 0)
            except error.XError:
                return False
            if not (at.x <= x < at.x + size.width and at.y <= y < at.y + size.height):
                return False
            it.unmap()
            self._display.sync()
            return True

    def close(self) -> None:
        with self._lock:
            if self._window is not None:
                self._window.destroy()
            self._display.close()
