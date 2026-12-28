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
    ImageFormat,
    MouseButton,
    Picture,
    Program,
    Rect,
    Screenshot,
    UiElement,
    WindowInfo,
)

_TINY_JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDABALDA4MChAODQ4SERATGCgaGBYWGDEjJR0oOjM9PDkzODdASFxOQERXRTc4UG1RV19iZ2hnPk1xeXBkeFxlZ2P/2wBDARESEhgVGC8aGi9jQjhCY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2P/wAARCAABAAEDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwDz+iiigD//2Q=="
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
    start_menu: list[tuple[str, str, str]] = field(default_factory=list)
    browser: str | None = "msedge.exe"  # the default one; None: it shows no window
    elements: dict[int, list[UiElement]] = field(default_factory=dict)
    texts: dict[int, str] = field(default_factory=dict)
    # Folder used to build a plausible image path for windows added without one
    # (tests point it at the fake %ProgramFiles%). None -> image path unknown.
    image_root: str | None = None
    indicator: str | None = None
    # Rectangles on the picture: left, top, width, height, colour.
    painted: list[tuple[int, int, int, int, str]] = field(default_factory=list)
    name: str = "fake"
    _next_hwnd: int = 1000
    _next_pid: int = 5_000_000  # above any real one
    # What is really behind a window (None: unknown), and the pages it shows.
    programs: dict[int, Program | None] = field(default_factory=dict)
    addresses: dict[int, list[str]] = field(default_factory=dict)

    # --- helpers for tests -------------------------------------------------
    def add_window(
        self,
        process_name: str,
        title: str = "Untitled",
        elevated: bool | None = False,
        image_path: str | None = None,
    ) -> WindowInfo:
        if image_path is None and self.image_root is not None:
            image_path = str(Path(self.image_root) / "FakeApps" / process_name.lower())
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
            image_path=image_path,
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

    def capture(
        self, monitor: int = 0, max_width: int = 1600, fmt: ImageFormat = "png"
    ) -> Screenshot:
        self.calls.append(("capture", monitor))
        if monitor > len(self.monitor_rects):
            raise ValueError("no such monitor")
        rect = self.virtual_screen() if monitor == 0 else self.monitor_rects[monitor - 1]
        scale = min(1.0, max_width / rect.width)
        return Screenshot(
            data=_TINY_JPEG if fmt == "jpeg" else _TINY_PNG,
            mime=f"image/{fmt}",
            width=round(rect.width * scale),
            height=round(rect.height * scale),
            origin_x=rect.left,
            origin_y=rect.top,
            monitor=monitor,
            scale=scale,
        )

    def picture(
        self, monitor: int = 0, max_width: int = 1600, unless: bytes = b""
    ) -> Picture | None:
        from PIL import Image

        self.calls.append(("picture", monitor))
        rect = self.virtual_screen() if monitor == 0 else self.monitor_rects[monitor - 1]
        scale = min(1.0, max_width / rect.width)
        size = (round(rect.width * scale), round(rect.height * scale))
        image = Image.new("RGB", size, "#27343f")
        for left, top, width, height, colour in list(self.painted):
            image.paste(colour, (left, top, left + width, top + height))
        raw = image.tobytes()
        return None if raw == unless else Picture(image, rect.left, rect.top, monitor, scale, raw)

    def capture_region(
        self, left: int, top: int, width: int, height: int, enlarge: int = 1
    ) -> Screenshot:
        self.calls.append(("capture_region", (left, top, width, height)))
        w, h = width * enlarge, height * enlarge
        return Screenshot(_TINY_JPEG, w, h, left, top, 0, float(enlarge), "image/jpeg")

    def active_window(self) -> WindowInfo | None:
        return next((w for w in self.windows if w.hwnd == self.foreground), None)

    def list_windows(self) -> list[WindowInfo]:
        return list(self.windows)

    def program(self, win: WindowInfo) -> Program | None:
        plain = Program(win.process_name, win.image_path, "")
        return self.programs.get(win.hwnd, plain)

    def page_addresses(self, hwnd: int) -> list[str]:
        return self.addresses.get(hwnd, [])

    def focus_window(self, hwnd: int, timeout_s: float = 2.0) -> bool:
        self.calls.append(("focus_window", hwnd))
        if self.focus_succeeds and any(w.hwnd == hwnd for w in self.windows):
            self.foreground = hwnd
            return True
        return False

    def launch(self, exe: Path, url: str | None = None) -> int:
        self.calls.append(("launch", str(exe)) if url is None else ("launch", (str(exe), url)))
        proc = self.launch_creates.get(exe.name.lower())
        if proc:
            self.add_window(proc, title=f"{proc} window", image_path=str(exe))
        self._next_pid += 1
        return self._next_pid

    def launch_app(self, launch_id: str) -> None:
        self.calls.append(("launch_app", launch_id))
        if launch_id in self.launch_creates:
            self.add_window(self.launch_creates[launch_id], title=launch_id)

    def open_page(self, url: str) -> None:
        self.calls.append(("open_page", url))
        if self.browser is not None:
            self.foreground = self.add_window(self.browser, title=url).hwnd

    def installed_apps(self) -> list[tuple[str, str, str]]:
        return list(self.start_menu)

    def ui_elements(self, hwnd: int, limit: int = 250) -> list[UiElement]:
        return self.elements.get(hwnd, [])[:limit]

    def window_text(self, hwnd: int, limit: int) -> str:
        return self.texts.get(hwnd, "")[:limit]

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

    def set_indicator(self, text: str | None) -> None:
        self.indicator = text
