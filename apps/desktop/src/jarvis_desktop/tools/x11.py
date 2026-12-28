"""The desktop of Linux with X11: windows, mouse and keyboard.

Everything goes through the X server, with the extensions XTEST (input) and X-Resource
(which program a window belongs to). Buttons and texts by name come from `atspi`.
Not for Wayland, which lets no program do any of this.
"""

from __future__ import annotations

import contextlib
import logging
import threading
import time
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import Any

from jarvis_desktop.text import whole
from jarvis_desktop.tools import linux_apps, package
from jarvis_desktop.tools.atspi import AtspiReader
from jarvis_desktop.tools.desktop import (
    ActionAbortedError,
    DesktopError,
    MouseButton,
    Program,
    Rect,
    UiElement,
    WindowInfo,
)
from jarvis_desktop.tools.keys import KEYSYMS, MODIFIERS, keysym_of
from jarvis_desktop.tools.screen import ScreenPictures

log = logging.getLogger(__name__)

_BUTTONS: dict[MouseButton, int] = {"left": 1, "middle": 2, "right": 3}
_WHEEL_UP, _WHEEL_DOWN = 4, 5
_CAPS_LOCK = 0xFFE5
_LOCK_MASK, _CONTROL_MASK, _ALT_MASK, _NUM_MASK, _SHIFT_MASK = 1 << 1, 1 << 2, 1 << 3, 1 << 4, 1
_FROM_THE_USER = 2  # window managers let a taskbar, unlike a program, change the front window
_KEY_HELD_S = 0.03  # window managers miss keys that are let go at once
_MAPPING_SETTLES_S = 0.15  # programs learn about new keys a moment later
_LISTED_TYPES = ("NORMAL", "DIALOG", "UTILITY")


class X11DesktopAdapter(ScreenPictures):  # pragma: no cover - needs a real X server
    name = "x11"

    def __init__(self, abort: Any) -> None:
        from Xlib import display

        self._abort = abort
        self._display = display.Display()
        self._root = self._display.screen().root
        self._lock = threading.RLock()  # one conversation with the X server at a time
        for extension in ("XTEST", "X-Resource"):
            if not self._display.has_extension(extension):
                raise DesktopError(f"this X server has no {extension}")
        self._atspi = AtspiReader()
        self._atspi.shadow = self._shadow
        self.before_pointer: Callable[[int, int], None] | None = None

    def wake(self) -> None:
        threading.Thread(target=self._atspi.wake, name="jarvis-atspi", daemon=True).start()

    # -- helpers ---------------------------------------------------------
    def _check_abort(self) -> None:
        if self._abort.is_set():
            raise ActionAbortedError("emergency stop is active")

    def _atom(self, name: str) -> int:
        return int(self._display.get_atom(name))

    def _property(self, window: Any, name: str) -> Any:
        from Xlib import X, error

        with contextlib.suppress(error.XError):
            found = window.get_full_property(self._atom(name), X.AnyPropertyType)
            return found.value if found is not None else None
        return None

    def _window(self, hwnd: int) -> Any:
        return self._display.create_resource_object("window", hwnd)

    def _pid(self, window: Any) -> int:
        """From the X server itself: _NET_WM_PID is only what the program says."""
        from Xlib.ext import res

        answer = self._display.res_query_client_ids(
            [{"client": window.id, "mask": res.LocalClientPIDMask}]
        )
        for found in answer.ids:
            if found.value:
                return int(found.value[0])
        return 0

    def _title(self, window: Any) -> str:
        for name in ("_NET_WM_NAME", "WM_NAME"):
            value = self._property(window, name)
            if value:
                data = value if isinstance(value, bytes) else str(value).encode()
                return whole(data.decode("utf-8", "replace"))
        return ""

    def _rect(self, window: Any) -> Rect:
        size = window.get_geometry()
        # Not the place from get_geometry: that is inside the frame of the window manager.
        at = self._root.translate_coords(window, 0, 0)
        return Rect(at.x, at.y, at.x + size.width, at.y + size.height)

    def _shadow(self, hwnd: int) -> tuple[int, int]:
        with self._lock:
            found = self._property(self._window(hwnd), "_GTK_FRAME_EXTENTS")
        return (int(found[0]), int(found[2])) if found is not None and len(found) == 4 else (0, 0)

    def _window_info(self, hwnd: int) -> WindowInfo | None:
        from Xlib import error

        window = self._window(hwnd)
        try:
            rect = self._rect(window)
            pid = self._pid(window)
            names = window.get_wm_class() or ("", "")
            title = self._title(window)
        except error.XError:
            return None  # it closed just now
        process, elevated, path = linux_apps.process_info(pid)
        return WindowInfo(hwnd, title, str(names[1]), pid, process, rect, elevated, path)

    def _listable(self, window: Any) -> bool:
        types = self._property(window, "_NET_WM_WINDOW_TYPE")
        if types is not None and len(types):
            wanted = {self._atom(f"_NET_WM_WINDOW_TYPE_{t}") for t in _LISTED_TYPES}
            if not wanted & set(types):
                return False
        states = self._property(window, "_NET_WM_STATE")
        hidden = self._atom("_NET_WM_STATE_SKIP_TASKBAR")
        return states is None or hidden not in set(states)

    # -- DesktopAdapter --------------------------------------------------
    def virtual_screen(self) -> Rect:
        with self._lock:
            size = self._root.get_geometry()
        return Rect(0, 0, size.width, size.height)

    def active_window(self) -> WindowInfo | None:
        with self._lock:
            found = self._property(self._root, "_NET_ACTIVE_WINDOW")
            if found is None or not len(found) or not found[0]:
                return None
            return self._window_info(int(found[0]))

    def list_windows(self) -> list[WindowInfo]:
        with self._lock:
            found = self._property(self._root, "_NET_CLIENT_LIST_STACKING")
            if found is None:
                found = self._property(self._root, "_NET_CLIENT_LIST")
            infos = [
                self._window_info(int(hwnd))
                for hwnd in reversed(found if found is not None else [])
                if self._listable(self._window(int(hwnd)))
            ]
        return [w for w in infos if w is not None and w.title]

    def program(self, win: WindowInfo) -> Program | None:
        if not win.image_path:
            return None
        return Program(win.process_name, win.image_path, linux_apps.name_of(win.image_path))

    def page_addresses(self, hwnd: int) -> list[str]:
        try:
            win = self._known(hwnd)
            return self._atspi.page_addresses(win) if win else []
        except Exception as e:  # unknown: JARVIS then asks for every step
            log.info("page address unavailable", extra={"fields": {"error": type(e).__name__}})
            return []

    def _known(self, hwnd: int) -> WindowInfo | None:
        with self._lock:
            return self._window_info(hwnd)

    def focus_window(self, hwnd: int, timeout_s: float = 2.0) -> bool:
        from Xlib import X
        from Xlib.protocol import event

        with self._lock:
            if self._window_info(hwnd) is None:
                return False
            message = event.ClientMessage(
                window=self._window(hwnd),
                client_type=self._atom("_NET_ACTIVE_WINDOW"),
                data=(32, [_FROM_THE_USER, X.CurrentTime, 0, 0, 0]),
            )
            mask = X.SubstructureRedirectMask | X.SubstructureNotifyMask
            self._root.send_event(message, event_mask=mask)
            self._display.flush()
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            active = self.active_window()
            if active is not None and active.hwnd == hwnd:
                return True
            time.sleep(0.05)
        return False

    def launch(self, exe: Path, url: str | None = None) -> int:
        return package.start([str(exe)] if url is None else [str(exe), url])

    def launch_app(self, launch_id: str) -> None:
        # The id is one of installed_apps(), never the model's words.
        package.start(linux_apps.command_of(launch_id))

    def open_page(self, url: str) -> None:
        package.open_page(url)

    def installed_apps(self) -> list[tuple[str, str, str]]:
        return linux_apps.installed()

    def read_controls(self, hwnd: int, limit: int = 250) -> list[UiElement]:
        win = self._known(hwnd)
        return self._atspi.read(win, limit) if win else []

    def ui_elements(self, hwnd: int, limit: int = 250) -> list[UiElement]:
        try:
            return self.read_controls(hwnd, limit)
        except Exception as e:
            log.info("ui elements unavailable", extra={"fields": {"error": type(e).__name__}})
            return []

    def window_text(self, hwnd: int, limit: int) -> str:
        try:
            win = self._known(hwnd)
            return self._atspi.text(win, limit) if win else ""
        except Exception as e:
            log.info("window text unavailable", extra={"fields": {"error": type(e).__name__}})
            return ""

    # -- mouse -------------------------------------------------------------
    def _fake(self, kind: int, detail: int = 0, x: int = 0, y: int = 0) -> None:
        from Xlib.ext import xtest

        xtest.fake_input(self._display, kind, detail, x=x, y=y)

    def mouse_move(self, x: int, y: int) -> None:
        from Xlib import X

        self._check_abort()
        if self.before_pointer is not None:
            self.before_pointer(x, y)
        with self._lock:
            self._fake(X.MotionNotify, x=x, y=y)
            self._display.sync()

    def _press_button(self, button: int) -> None:
        from Xlib import X

        with self._lock:
            self._fake(X.ButtonPress, button)
            self._fake(X.ButtonRelease, button)
            self._display.sync()

    def mouse_click(self, x: int, y: int, button: MouseButton = "left", count: int = 1) -> None:
        self.mouse_move(x, y)
        for _ in range(count):
            self._check_abort()
            self._press_button(_BUTTONS[button])

    def mouse_scroll(self, x: int, y: int, notches: int) -> None:
        self.mouse_move(x, y)
        for _ in range(abs(notches)):
            self._check_abort()
            self._press_button(_WHEEL_UP if notches > 0 else _WHEEL_DOWN)
            time.sleep(0.02)

    # -- keyboard ----------------------------------------------------------
    def _state(self) -> int:
        return int(self._root.query_pointer().mask)

    def _keyboard(self) -> tuple[int, list[Sequence[int]]]:
        """The first key code, and what every key makes without and with Shift."""
        info = self._display.display.info
        first, last = info.min_keycode, info.max_keycode
        return first, list(self._display.get_keyboard_mapping(first, last - first + 1))

    def _tap(self, code: int, shift: int = 0) -> None:
        from Xlib import X

        if shift:
            self._fake(X.KeyPress, shift)
        self._fake(X.KeyPress, code)
        self._fake(X.KeyRelease, code)
        if shift:
            self._fake(X.KeyRelease, shift)
        self._display.sync()

    def type_text(self, text: str) -> None:
        """Characters that this keyboard has no key for get one for a moment."""
        with self._lock:
            caps = self._display.keysym_to_keycode(_CAPS_LOCK)
            locked = bool(self._state() & _LOCK_MASK) and caps
            if locked:
                self._tap(caps)
            first, rows = self._keyboard()
            other_language = (self._state() >> 13) & 3  # then the first keys do not count
            plan = plan_typing(text, first, [] if other_language else rows, _free(first, rows))
            shift = self._display.keysym_to_keycode(KEYSYMS["shift"])
            width = max(len(rows[0]), 2) if rows else 2
            borrowed: set[int] = set()
            try:
                for lent, taps in plan:
                    for code, sym in lent.items():
                        self._display.change_keyboard_mapping(code, [[sym] * width])
                        borrowed.add(code)
                    if lent:
                        self._display.sync()
                        time.sleep(_MAPPING_SETTLES_S)
                    for code, shifted in taps:
                        self._check_abort()
                        self._tap(code, shift if shifted else 0)
                        time.sleep(0.004)
                    if lent:
                        time.sleep(_MAPPING_SETTLES_S)  # before these keys mean something else
            finally:
                for code in borrowed:
                    self._display.change_keyboard_mapping(code, [[0] * width])
                if locked:
                    self._tap(caps)
                self._display.sync()

    def press_keys(self, keys: Sequence[str]) -> None:
        from Xlib import X

        self._check_abort()
        with self._lock:
            codes = [self._display.keysym_to_keycode(KEYSYMS[k]) for k in keys]
            if not all(codes):
                raise DesktopError("this keyboard has no such key")
            pressed: list[int] = []
            try:
                for code in codes:
                    self._fake(X.KeyPress, code)
                    pressed.append(code)
                    self._display.sync()
                    time.sleep(_KEY_HELD_S)
            finally:
                for code in reversed(pressed):
                    self._fake(X.KeyRelease, code)
                self._display.sync()

    def release_all(self) -> None:
        from Xlib import X

        with contextlib.suppress(Exception), self._lock:
            down = self._display.query_keymap()
            for key in sorted(MODIFIERS):
                code = self._display.keysym_to_keycode(KEYSYMS[key])
                if code and down[code // 8] & (1 << (code % 8)):
                    self._fake(X.KeyRelease, code)
            state = self._state()
            for button in _BUTTONS.values():
                if state & (1 << (7 + button)):  # Button1Mask is 1 << 8
                    self._fake(X.ButtonRelease, button)
            self._display.sync()

    def set_indicator(self, text: str | None) -> None:
        return  # the water ball and the phone show it


def _free(first: int, rows: Sequence[Sequence[int]]) -> list[int]:
    """Key codes without any meaning."""
    return [first + n for n, row in enumerate(rows) if not any(row)]


Plan = list[tuple[dict[int, int], list[tuple[int, bool]]]]


def plan_typing(text: str, first: int, rows: Sequence[Sequence[int]], free: Sequence[int]) -> Plan:
    """How to type a text: parts of (keys to lend: code -> keysym, taps: (code, Shift?)).

    A new part begins when more other characters are needed than there are free keys."""
    known: dict[int, tuple[int, bool]] = {}
    for n, row in enumerate(rows):
        for shifted, sym in enumerate(row[:2]):
            if sym:
                known.setdefault(sym, (first + n, bool(shifted)))
    out: Plan = [({}, [])]
    for char in text.replace("\r\n", "\n").replace("\r", "\n"):
        sym = keysym_of(char)
        if sym in known:
            out[-1][1].append(known[sym])
            continue
        lent, taps = out[-1]
        code = next((c for c, s in lent.items() if s == sym), None)
        if code is None:
            if not free:
                raise DesktopError("this keyboard has no key left for other characters")
            if len(lent) == len(free):
                lent, taps = {}, []
                out.append((lent, taps))
            code = free[len(lent)]
            lent[code] = sym
        taps.append((code, False))
    return out


class Hotkey:  # pragma: no cover - needs a real X server
    """Keys that work in any program. ``on_press`` is called in a thread of its own."""

    def __init__(self, on_press: Callable[[], None], key: str, mods: int) -> None:
        self._on_press, self._key, self._mods = on_press, key, mods
        self._display: Any = None
        self._thread: threading.Thread | None = None
        self._closing = threading.Event()

    def _all_mods(self) -> Iterable[int]:
        for more in (0, _LOCK_MASK, _NUM_MASK, _LOCK_MASK | _NUM_MASK):
            yield self._mods | more  # also with Caps Lock and Num Lock on

    def start(self, timeout_s: float = 2.0) -> bool:
        """False when another program has these keys."""
        from Xlib import X, display, error

        self._display = display.Display()
        root = self._display.screen().root
        code = self._display.keysym_to_keycode(KEYSYMS[self._key])
        taken = error.CatchError(error.BadAccess)
        for mods in self._all_mods():
            root.grab_key(code, mods, True, X.GrabModeAsync, X.GrabModeAsync, onerror=taken)
        self._display.sync()
        if not code or taken.get_error():
            self._display.close()
            return False
        self._thread = threading.Thread(target=self._run, name="jarvis-hotkey", daemon=True)
        self._thread.start()
        return True

    def _run(self) -> None:
        import select

        from Xlib import X

        while not self._closing.is_set():
            if not self._display.pending_events():
                select.select([self._display], [], [], 0.5)
                continue
            if self._display.next_event().type == X.KeyPress:
                try:
                    self._on_press()
                except Exception:
                    log.exception("hotkey handler failed")
        self._display.close()  # gives the keys back

    def close(self) -> None:
        self._closing.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)


class StopHotkey(Hotkey):  # pragma: no cover
    def __init__(self, on_press: Callable[[], None]) -> None:
        super().__init__(on_press, "s", _CONTROL_MASK | _ALT_MASK | _SHIFT_MASK)


class TalkHotkey(Hotkey):  # pragma: no cover
    def __init__(self, on_press: Callable[[], None]) -> None:
        super().__init__(on_press, "j", _CONTROL_MASK | _ALT_MASK)
