"""In-memory desktop used by tests and by ``--fake`` dev mode on non-Windows hosts.

It performs no OS input at all; it records calls so tests can assert on them.
"""

from __future__ import annotations

import base64
import threading
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from jarvis_desktop.tools.desktop import (
    ActionAbortedError,
    MouseButton,
    Rect,
    Screenshot,
    WindowInfo,
)

# 1x1 transparent PNG.
_TINY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
)


@dataclass
class FakeDesktopAdapter:
    abort: threading.Event = field(default_factory=threading.Event)
    # Two monitors: one 1920x1080 primary, one 1280x1024 to its LEFT (negative x).
    monitor_rects: list[Rect] = field(
        default_factory=lambda: [Rect(0, 0, 1920, 1080), Rect(-1280, 0, 0, 1024)]
    )
    windows: list[WindowInfo] = field(default_factory=list)
    foreground: int | None = None
    calls: list[tuple[str, Any]] = field(default_factory=list)
    # Map exe basename -> process name of the window that appears after launch.
    launch_creates: dict[str, str] = field(default_factory=dict)
    focus_succeeds: bool = True
    name: str = "fake"
    _next_hwnd: int = 1000
    _next_pid: int = 5000

    # --- helpers for tests -------------------------------------------------
    def add_window(
        self, process_name: str, title: str = "Untitled", elevated: bool | None = False
    ) -> WindowInfo:
        self._next_hwnd += 1
        self._next_pid += 1
        win = WindowInfo(
            hwnd=self._next_hwnd,
            title=title,
            class_name="FakeWindow",
            pid=self._next_pid,
            process_name=process_name.lower(),
            rect=Rect(100, 100, 900, 700),
            is_elevated=elevated,
        )
        self.windows.append(win)
        return win

    def _check_abort(self) -> None:
        if self.abort.is_set():
            raise ActionAbortedError("emergency stop is active")

    # --- DesktopAdapter ----------------------------------------------------
    def virtual_screen(self) -> Rect:
        return Rect(
            min(r.left for r in self.monitor_rects),
            min(r.top for r in self.monitor_rects),
            max(r.right for r in self.monitor_rects),
            max(r.bottom for r in self.monitor_rects),
        )

    def monitors(self) -> list[Rect]:
        return list(self.monitor_rects)

    def capture(self, monitor: int = 0, max_width: int = 1600) -> Screenshot:
        self.calls.append(("capture", monitor))
        if monitor > len(self.monitor_rects):
            raise ValueError("no such monitor")
        rect = self.virtual_screen() if monitor == 0 else self.monitor_rects[monitor - 1]
        scale = min(1.0, max_width / rect.width)
        return Screenshot(
            png=_TINY_PNG,
            width=round(rect.width * scale),
            height=round(rect.height * scale),
            origin_x=rect.left,
            origin_y=rect.top,
            monitor=monitor,
            scale=scale,
        )

    def active_window(self) -> WindowInfo | None:
        return next((w for w in self.windows if w.hwnd == self.foreground), None)

    def list_windows(self) -> list[WindowInfo]:
        return list(self.windows)

    def focus_window(self, hwnd: int, timeout_s: float = 2.0) -> bool:
        self.calls.append(("focus_window", hwnd))
        if self.focus_succeeds and any(w.hwnd == hwnd for w in self.windows):
            self.foreground = hwnd
            return True
        return False

    def launch(self, exe: Path) -> int:
        self.calls.append(("launch", str(exe)))
        proc = self.launch_creates.get(exe.name.lower())
        if proc:
            self.add_window(proc, title=f"{proc} window")
        self._next_pid += 1
        return self._next_pid

    def mouse_move(self, x: int, y: int) -> None:
        self._check_abort()
        self.calls.append(("mouse_move", (x, y)))

    def mouse_click(self, x: int, y: int, button: MouseButton = "left", count: int = 1) -> None:
        self._check_abort()
        self.calls.append(("mouse_click", (x, y, button, count)))

    def mouse_scroll(self, x: int, y: int, notches: int) -> None:
        self._check_abort()
        self.calls.append(("mouse_scroll", (x, y, notches)))

    def type_text(self, text: str) -> None:
        self._check_abort()
        self.calls.append(("type_text", text))

    def press_keys(self, keys: Sequence[str]) -> None:
        self._check_abort()
        self.calls.append(("press_keys", tuple(keys)))

    def release_all(self) -> None:
        self.calls.append(("release_all", None))
