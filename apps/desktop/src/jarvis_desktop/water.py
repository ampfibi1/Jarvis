"""Draws water on a thread of its own, so that no window ever waits for a picture."""

from __future__ import annotations

import contextlib
import logging
import sys
import time
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from functools import cache
from typing import Any

if sys.platform == "linux":
    from jarvis_desktop.water_gl import LinuxPainter as Painter
elif sys.platform == "darwin":
    from jarvis_desktop.water_gl import MacPainter as Painter
else:
    from jarvis_desktop.water_gl import Painter

log = logging.getLogger(__name__)


class Studio:
    def __init__(self, program: Callable[[], str] | None = None) -> None:
        self._program = program  # what it draws; the ball if nothing else is said
        self._hand = ThreadPoolExecutor(1, thread_name_prefix="water")
        self._painter: Painter | None = None
        self._tried = False
        self._took = 0.0  # seconds, for the last picture
        self._plain = False  # it went wrong once: draw in the simplest way

    def _open(self) -> Painter | None:
        if not self._tried:
            self._tried = True
            try:
                self._painter = Painter(self._program()) if self._program else Painter()
                self._painter.plain = self._plain
            except (OSError, AttributeError) as e:
                log.info("the water is drawn without the graphics chip: %s", e)
        return self._painter

    @property
    def no_chip(self) -> bool:
        """The graphics chip cannot draw water; known after the first picture."""
        return self._tried and self._painter is None

    def ask(self, draw: Callable[..., Any], *how: Any) -> Future[Any]:
        """``draw(painter, *how)`` as soon as possible."""
        return self._hand.submit(self._timed, draw, how)

    def at_rest(self, ms: int) -> int:
        """How long to wait before the next picture while nothing happens. Without a graphics
        chip the processor draws, and then the water gets a quarter of one core at most."""
        return ms if self._took < 0.04 else max(ms, min(2000, round(self._took * 4000)))

    def _timed(self, draw: Callable[..., Any], how: tuple[Any, ...]) -> Any:
        began = time.perf_counter()
        try:
            return self._draw(draw, how)
        finally:
            self._took = time.perf_counter() - began

    def _draw(self, draw: Callable[..., Any], how: tuple[Any, ...]) -> Any:
        """The graphics driver may go away (an update, a crash), or give wrong pictures:
        start it once more, and do without it if that does not help."""
        for again in (True, False):
            painter = self._open()
            try:
                return draw(painter, *how)
            except OSError as e:
                if painter is None:
                    raise
                log.warning("the graphics chip stopped drawing the water: %s", e)
                self._painter, self._tried, self._plain = None, not again, True
                with contextlib.suppress(OSError):
                    painter.close()
        return draw(None, *how)


@cache
def studio() -> Studio:
    """The one for the whole program; made when the first water is shown."""
    return Studio()


@cache
def door_studio() -> Studio:
    """For the water between the ball and the window."""
    from jarvis_desktop.door import program

    return Studio(program)
