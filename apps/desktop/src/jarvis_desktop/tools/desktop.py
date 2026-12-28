"""Desktop adapter interface.

Every operating-system interaction goes through ``DesktopAdapter`` so that the
Win32 implementation can be swapped for a fake in tests. Validation and
policy live *above* this layer.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Protocol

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
class Program:
    """The program that a window really belongs to."""

    process: str  # lower-case, like WindowInfo.process_name
    image_path: str | None
    name: str  # what the program calls itself; may be empty


@dataclass(frozen=True)
class UiElement:
    """One control of a window, as the program itself describes it."""

    ref: int  # number shown to the model; valid for one observation only
    role: str
    name: str
    rect: Rect
    value: str = ""  # contents of a text box; never a password
    enabled: bool = True
    state: str | None = None  # "on" / "selected"
    automation_id: str = ""

    @property
    def center(self) -> tuple[int, int]:
        return (self.rect.left + self.rect.right) // 2, (self.rect.top + self.rect.bottom) // 2

    def same_control(self, other: UiElement) -> bool:
        return (self.role, self.name, self.automation_id) == (
            other.role,
            other.name,
            other.automation_id,
        )

    def label(self) -> str:
        return f'{self.role} "{self.name}"' if self.name else f"unnamed {self.role}"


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


@dataclass(frozen=True)
class Picture:
    """A picture of the screen that is not packed yet."""

    image: Any  # a PIL image
    origin_x: int
    origin_y: int
    monitor: int
    scale: float
    raw: bytes = b""  # as Windows gave it, to see quickly that nothing changed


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
    def picture(
        self, monitor: int = 0, max_width: int = 1600, unless: bytes = b""
    ) -> Picture | None:
        """None when the screen is still the same as `unless`, a `Picture.raw`."""
        ...

    def capture_region(
        self, left: int, top: int, width: int, height: int, enlarge: int = 1
    ) -> Screenshot: ...
    def active_window(self) -> WindowInfo | None: ...
    def list_windows(self) -> list[WindowInfo]: ...
    def program(self, win: WindowInfo) -> Program | None:
        """The program behind a window, also when Windows draws the window for it."""
        ...

    def page_addresses(self, hwnd: int) -> list[str]:
        """Addresses of the web pages a browser window shows, from the browser itself."""
        ...

    def focus_window(self, hwnd: int, timeout_s: float = 2.0) -> bool: ...
    def launch(self, exe: Path, url: str | None = None) -> int: ...
    def launch_app(self, launch_id: str) -> None: ...
    def open_page(self, url: str) -> None:
        """In the person's own default browser. The caller has checked the address."""
        ...

    def installed_apps(self) -> list[tuple[str, str, str]]: ...
    def ui_elements(self, hwnd: int, limit: int = 250) -> list[UiElement]: ...
    def window_text(self, hwnd: int, limit: int) -> str: ...
    def mouse_move(self, x: int, y: int) -> None: ...
    def mouse_click(self, x: int, y: int, button: MouseButton = "left", count: int = 1) -> None: ...
    def mouse_scroll(self, x: int, y: int, notches: int) -> None: ...
    def type_text(self, text: str) -> None: ...
    def press_keys(self, keys: Sequence[str]) -> None: ...
    def release_all(self) -> None: ...
    def set_indicator(self, text: str | None) -> None: ...
