"""Desktop adapter interface.

Every operating-system interaction goes through ``DesktopAdapter`` so that the
Win32 implementation can be swapped for a fake in tests (and, later, for other
backends such as UI Automation). Validation and policy live *above* this layer.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol

MouseButton = Literal["left", "right", "middle"]
ImageFormat = Literal["png", "jpeg"]


@dataclass(frozen=True)
class Rect:
    left: int
    top: int
    right: int  # exclusive
    bottom: int  # exclusive

    def contains(self, x: int, y: int) -> bool:
        return self.left <= x < self.right and self.top <= y < self.bottom

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top


@dataclass(frozen=True)
class WindowInfo:
    hwnd: int
    title: str
    class_name: str
    pid: int
    process_name: str  # lower-case image basename, e.g. "notepad.exe"
    rect: Rect
    # True/False when known; None when the agent could not query the process
    # token (treated as "possibly elevated" by the executor).
    is_elevated: bool | None
    # Full image path of the owning process, or None if it could not be read.
    # Used to tell an allowlisted app from a same-named exe elsewhere. Never sent
    # to clients or the model (it can contain the Windows user name).
    image_path: str | None = None


@dataclass(frozen=True)
class Screenshot:
    data: bytes
    width: int
    height: int
    origin_x: int
    origin_y: int
    monitor: int
    # Factor applied when downscaling: screen_px = image_px / scale + origin.
    scale: float
    mime: str = "image/png"


class ActionAbortedError(RuntimeError):
    """Raised by an adapter when the kill switch trips mid-action."""


class DesktopError(RuntimeError):
    """An adapter-level failure (OS call failed, input was not delivered...)."""


class DesktopAdapter(Protocol):
    name: str

    def virtual_screen(self) -> Rect: ...
    def monitors(self) -> list[Rect]: ...
    def capture(
        self, monitor: int = 0, max_width: int = 1600, fmt: ImageFormat = "png"
    ) -> Screenshot: ...
    def capture_region(self, left: int, top: int, width: int, height: int) -> Screenshot: ...
    def active_window(self) -> WindowInfo | None: ...
    def list_windows(self) -> list[WindowInfo]: ...
    def focus_window(self, hwnd: int, timeout_s: float = 2.0) -> bool: ...
    def launch(self, exe: Path, url: str | None = None) -> int: ...
    def mouse_move(self, x: int, y: int) -> None: ...
    def mouse_click(self, x: int, y: int, button: MouseButton = "left", count: int = 1) -> None: ...
    def mouse_scroll(self, x: int, y: int, notches: int) -> None: ...
    def type_text(self, text: str) -> None: ...
    def press_keys(self, keys: Sequence[str]) -> None: ...
    def release_all(self) -> None: ...
    def set_indicator(self, text: str | None) -> None: ...
