"""The desktop of a Mac: windows, mouse and keyboard.

Pictures, windows and input go through Quartz, buttons and texts by name through `ax`.
macOS lets a program do this only after the person has allowed it in System Settings:
"Accessibility" for mouse, keys and buttons, "Screen Recording" for pictures and titles.
"""

from __future__ import annotations

import contextlib
import ctypes
import logging
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from jarvis_desktop.security.apps import BROWSER_PROCESSES
from jarvis_desktop.text import whole
from jarvis_desktop.tools import mac_apps, package
from jarvis_desktop.tools.ax import AxReader, _services, window_id
from jarvis_desktop.tools.desktop import (
    ActionAbortedError,
    DesktopError,
    MouseButton,
    Program,
    Rect,
    UiElement,
    WindowInfo,
)
from jarvis_desktop.tools.keys import MAC_FLAGS, MAC_KEYS, MAC_MEDIA, mac_combo
from jarvis_desktop.tools.screen import ScreenPictures

log = logging.getLogger(__name__)

_KEY_HELD_S = 0.02
_NORMAL_LAYER = 0
_WINDOW_LAYERS = (_NORMAL_LAYER, 3, 8)  # and palettes, and questions of a program
_SMALLEST = 40  # smaller windows are helpers that nobody sees


def allowed() -> tuple[bool, bool]:  # pragma: no cover - Mac only
    """Whether macOS lets JARVIS (use mouse and keys, see the screen)."""
    import ApplicationServices as ax
    import Quartz

    return bool(ax.AXIsProcessTrusted()), bool(Quartz.CGPreflightScreenCaptureAccess())


def ask_for(what: str) -> None:  # pragma: no cover - Mac only
    """Lets macOS put JARVIS on the list of this setting, and opens it."""
    import ApplicationServices as ax
    import Quartz

    if getattr(sys, "frozen", False):
        # The list may still have the JARVIS from before an update: switched on, but for a
        # program that is no longer there. This takes only our own entry out.
        subprocess.run(
            ["/usr/bin/tccutil", "reset", what, "com.jarvis.desktop"],
            capture_output=True,
            timeout=10,
            check=False,
        )
    if what == "Accessibility":
        ax.AXIsProcessTrustedWithOptions({ax.kAXTrustedCheckOptionPrompt: True})
    else:
        Quartz.CGRequestScreenCaptureAccess()
    page = f"x-apple.systempreferences:com.apple.preference.security?Privacy_{what}"
    package.start(["/usr/bin/open", page])


class MacDesktopAdapter(ScreenPictures):  # pragma: no cover - needs a real Mac
    name = "mac"

    def __init__(self, abort: Any) -> None:
        self._abort = abort
        self._ax = AxReader()
        self._typing = threading.Lock()
        self.before_pointer: Callable[[int, int], None] | None = None

    # -- windows ---------------------------------------------------------
    def _check_abort(self) -> None:
        if self._abort.is_set():
            raise ActionAbortedError("emergency stop is active")

    @staticmethod
    def _on_screen() -> list[dict[str, Any]]:
        """What is on the screen now, from the front to the back."""
        import Quartz

        what = Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements
        return list(Quartz.CGWindowListCopyWindowInfo(what, Quartz.kCGNullWindowID) or ())

    @staticmethod
    def _rect(window: dict[str, Any]) -> Rect:
        at = window["kCGWindowBounds"]
        left, top = round(at["X"]), round(at["Y"])
        return Rect(left, top, left + round(at["Width"]), top + round(at["Height"]))

    def _info(self, window: dict[str, Any]) -> WindowInfo:
        pid = int(window["kCGWindowOwnerPID"])
        process, other, path = mac_apps.process_info(pid)
        app = str(window.get("kCGWindowOwnerName") or "")
        title = whole(str(window.get("kCGWindowName") or app))  # many have no title
        hwnd = int(window["kCGWindowNumber"])
        return WindowInfo(hwnd, title, app, pid, process, self._rect(window), other, path)

    def _windows(self) -> list[dict[str, Any]]:
        return [
            w
            for w in self._on_screen()
            if w.get("kCGWindowLayer") in _WINDOW_LAYERS
            and w.get("kCGWindowAlpha", 1) > 0
            and min(w["kCGWindowBounds"]["Width"], w["kCGWindowBounds"]["Height"]) >= _SMALLEST
        ]

    def virtual_screen(self) -> Rect:
        found = self.monitors()
        return Rect(
            min(m.left for m in found),
            min(m.top for m in found),
            max(m.right for m in found),
            max(m.bottom for m in found),
        )

    @staticmethod
    def _front_pid() -> int:
        """The program that gets the keys. NSWorkspace knows it only in a program whose main
        thread waits for events, which the one for the command line does not."""
        lib = _services()
        number = (ctypes.c_uint32 * 2)()
        pid = ctypes.c_int32(0)
        if lib.GetFrontProcess(number) or lib.GetProcessPID(number, ctypes.byref(pid)):
            return 0
        return pid.value

    def active_window(self) -> WindowInfo | None:
        import objc

        with objc.autorelease_pool():
            pid = self._front_pid()
            windows = [w for w in self._on_screen() if w.get("kCGWindowOwnerPID") == pid]
            if not windows:
                return None
            focused = self._ax.ask(self._ax.app(pid), "AXFocusedWindow")
            number = window_id(focused) if focused is not None else 0
            normal = [w for w in windows if w.get("kCGWindowLayer") == _NORMAL_LAYER]
            for window in windows:
                if window["kCGWindowNumber"] == number:
                    return self._info(window)
            return self._info(normal[0]) if normal else None

    def list_windows(self) -> list[WindowInfo]:
        import objc

        with objc.autorelease_pool():
            return [info for info in map(self._info, self._windows()) if info.title]

    def _known(self, hwnd: int) -> WindowInfo | None:
        for window in self._on_screen():
            if window["kCGWindowNumber"] == hwnd:
                return self._info(window)
        return None

    def program(self, win: WindowInfo) -> Program | None:
        if not win.image_path:
            return None
        return Program(win.process_name, win.image_path, mac_apps.name_of(win.image_path))

    def page_addresses(self, hwnd: int) -> list[str]:
        try:
            win = self._known(hwnd)
            return self._ax.page_addresses(win) if win else []
        except Exception as e:  # unknown: JARVIS then asks for every step
            log.info("page address unavailable", extra={"fields": {"error": type(e).__name__}})
            return []

    def focus_window(self, hwnd: int, timeout_s: float = 2.0) -> bool:
        import objc

        with objc.autorelease_pool():
            win = self._known(hwnd)
            if win is None:
                return False
            window = self._ax.window(win)
            if window is not None:
                self._ax.do(window, "AXRaise")
                self._ax.set(window, "AXMain", True)
            self._ax.set(self._ax.app(win.pid), "AXFrontmost", True)
        deadline = time.monotonic() + timeout_s
        in_front = False
        while time.monotonic() < deadline:
            active = self.active_window()
            in_front = active is not None and active.hwnd == hwnd
            # It has the keys a moment before it lies over the others. Until then a click
            # would still land in the window that covers it.
            if in_front and win.pid == self._top_pid():
                return True
            time.sleep(0.05)
        return in_front

    def _top_pid(self) -> int:
        """The program whose ordinary window lies over all others."""
        import objc

        with objc.autorelease_pool():
            for window in self._windows():
                if window.get("kCGWindowLayer") == _NORMAL_LAYER:
                    return int(window["kCGWindowOwnerPID"])
        return 0

    # -- programs ----------------------------------------------------------
    def launch(self, exe: Path, url: str | None = None) -> int:
        return package.start(mac_apps.command_of(str(exe), url))

    def launch_app(self, launch_id: str) -> None:
        # The id is one of installed_apps(), never the model's words.
        package.start(mac_apps.command_of(launch_id))

    def open_page(self, url: str) -> None:
        package.open_page(url)

    def installed_apps(self) -> list[tuple[str, str, str]]:
        return mac_apps.installed()

    # -- controls ------------------------------------------------------------
    def read_controls(self, hwnd: int, limit: int = 250) -> list[UiElement]:
        win = self._known(hwnd)
        if win is None:
            return []
        browser = win.process_name in BROWSER_PROCESSES
        return self._ax.read(win, limit, browser, self.virtual_screen())

    def ui_elements(self, hwnd: int, limit: int = 250) -> list[UiElement]:
        try:
            return self.read_controls(hwnd, limit)
        except Exception as e:
            log.info("ui elements unavailable", extra={"fields": {"error": type(e).__name__}})
            return []

    def window_text(self, hwnd: int, limit: int) -> str:
        try:
            win = self._known(hwnd)
            if win is None:
                return ""
            return self._ax.text(win, limit, win.process_name in BROWSER_PROCESSES)
        except Exception as e:
            log.info("window text unavailable", extra={"fields": {"error": type(e).__name__}})
            return ""

    # -- mouse -------------------------------------------------------------
    def _mouse(self, kind: int, x: int, y: int, button: int = 0, clicks: int = 0) -> None:
        import Quartz

        event = Quartz.CGEventCreateMouseEvent(None, kind, (x, y), button)
        Quartz.CGEventSetFlags(event, 0)
        if clicks:
            Quartz.CGEventSetIntegerValueField(event, Quartz.kCGMouseEventClickState, clicks)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)

    def _keep_off_questions(self, x: int, y: int) -> None:
        """macOS asks "may this program ...?" in a window over all others, which is not the
        one in front. Only the person at the Mac may answer it."""
        for window in self._on_screen():
            if window.get("kCGWindowAlpha", 1) > 0 and self._rect(window).contains(x, y):
                name, _, _ = mac_apps.process_info(int(window["kCGWindowOwnerPID"]))
                if name in mac_apps.GUARDS:
                    raise DesktopError("a question of macOS is there: answer it at the Mac")
                if window.get("kCGWindowLayer") == _NORMAL_LAYER:
                    return

    def mouse_move(self, x: int, y: int) -> None:
        import Quartz

        self._check_abort()
        if self.before_pointer is not None:
            self.before_pointer(x, y)
        self._mouse(Quartz.kCGEventMouseMoved, x, y)

    def mouse_click(self, x: int, y: int, button: MouseButton = "left", count: int = 1) -> None:
        import Quartz

        self._keep_off_questions(x, y)
        self.mouse_move(x, y)
        time.sleep(0.03)
        number, down, up = {
            "left": (0, Quartz.kCGEventLeftMouseDown, Quartz.kCGEventLeftMouseUp),
            "right": (1, Quartz.kCGEventRightMouseDown, Quartz.kCGEventRightMouseUp),
            "middle": (2, Quartz.kCGEventOtherMouseDown, Quartz.kCGEventOtherMouseUp),
        }[button]
        for clicks in range(1, count + 1):
            self._check_abort()
            self._mouse(down, x, y, number, clicks)
            time.sleep(_KEY_HELD_S)
            self._mouse(up, x, y, number, clicks)
            time.sleep(_KEY_HELD_S)

    def mouse_scroll(self, x: int, y: int, notches: int) -> None:
        import Quartz

        self.mouse_move(x, y)
        lines = 3 if notches > 0 else -3  # as far as one step of a mouse wheel on Windows
        for _ in range(abs(notches)):
            self._check_abort()
            event = Quartz.CGEventCreateScrollWheelEvent(
                None, Quartz.kCGScrollEventUnitLine, 1, lines
            )
            Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)
            time.sleep(0.02)

    # -- keyboard ----------------------------------------------------------
    @staticmethod
    def _key(code: int, down: bool, flags: int, text: str = "") -> None:
        import Quartz

        event = Quartz.CGEventCreateKeyboardEvent(None, code, down)
        if text:
            units = len(text.encode("utf-16-le")) // 2
            Quartz.CGEventKeyboardSetUnicodeString(event, units, text)
        # Without this the event takes over what was held at the key press before.
        Quartz.CGEventSetFlags(event, flags)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)

    @staticmethod
    def _code_of(key: str) -> int:
        """Letters are elsewhere on a French or a German keyboard: ask this one."""
        import Quartz

        if len(key) == 1:
            for code in range(51):
                event = Quartz.CGEventCreateKeyboardEvent(None, code, True)
                Quartz.CGEventSetFlags(event, 0)
                if Quartz.CGEventKeyboardGetUnicodeString(event, 4, None, None)[1] == key:
                    return code
        return MAC_KEYS[key]

    def type_text(self, text: str) -> None:
        special = {"\n": MAC_KEYS["enter"], "\t": MAC_KEYS["tab"]}
        with self._typing:
            for char in text.replace("\r\n", "\n").replace("\r", "\n"):
                self._check_abort()
                code = special.get(char)
                for down in (True, False):
                    self._key(code or 0, down, 0, "" if code is not None else char)
                time.sleep(0.004)

    def _press_media(self, number: int) -> None:
        import AppKit
        import Quartz

        for state in (0xA, 0xB):  # down, up
            make = AppKit.NSEvent.otherEventWithType_location_modifierFlags_timestamp_windowNumber_context_subtype_data1_data2_  # noqa: E501
            event = make(14, (0, 0), state << 8, 0, 0, None, 8, number << 16 | state << 8, -1)
            Quartz.CGEventPost(Quartz.kCGHIDEventTap, event.CGEvent())

    def press_keys(self, keys: Sequence[str]) -> None:
        self._check_abort()
        if len(keys) == 1 and keys[0] in MAC_MEDIA:
            self._press_media(MAC_MEDIA[keys[0]])
            return
        held, main = mac_combo(keys)
        code = self._code_of(main)
        with self._typing:
            flags, pressed = 0, []
            try:
                for name in held:
                    flags |= MAC_FLAGS[name]
                    self._key(MAC_KEYS[name], True, flags)
                    pressed.append(name)
                    time.sleep(_KEY_HELD_S)
                self._key(code, True, flags)
                time.sleep(_KEY_HELD_S)
                self._key(code, False, flags)
            finally:
                for name in reversed(pressed):
                    flags &= ~MAC_FLAGS[name]
                    self._key(MAC_KEYS[name], False, flags)

    def release_all(self) -> None:
        import Quartz

        with contextlib.suppress(Exception):
            state = Quartz.kCGEventSourceStateCombinedSessionState
            held = Quartz.CGEventSourceFlagsState(state)
            for name, flag in MAC_FLAGS.items():
                if held & flag:
                    self._key(MAC_KEYS[name], False, 0)
            at = Quartz.CGEventGetLocation(Quartz.CGEventCreate(None))
            ups = (Quartz.kCGEventLeftMouseUp, Quartz.kCGEventRightMouseUp)
            for button, up in enumerate(ups):
                if Quartz.CGEventSourceButtonState(state, button):
                    self._mouse(up, at.x, at.y, button)

    def set_indicator(self, text: str | None) -> None:
        return  # the water ball and the phone show it


class Hotkey:  # pragma: no cover - needs a real Mac
    """Keys that work in any program, and that the program in front does not get.

    ``on_press`` is called in a thread of its own."""

    def __init__(self, on_press: Callable[[], None], key: str, mods: Sequence[str]) -> None:
        self._on_press, self._code = on_press, MAC_KEYS[key]
        self._flags = sum(MAC_FLAGS[m] for m in mods)
        self._loop: Any = None
        self._tap: Any = None
        self._ready = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self, timeout_s: float = 2.0) -> bool:
        """False when macOS does not let JARVIS listen for keys. It is not asked here: its
        question would cover the window at the very first start, before anybody knows why."""
        if not allowed()[0]:
            return False
        self._thread = threading.Thread(target=self._run, name="jarvis-hotkey", daemon=True)
        self._thread.start()
        self._ready.wait(timeout_s)
        return self._tap is not None

    def _heard(self, _proxy: Any, kind: int, event: Any, _more: Any) -> Any:
        import Quartz

        if kind in (Quartz.kCGEventTapDisabledByTimeout, Quartz.kCGEventTapDisabledByUserInput):
            Quartz.CGEventTapEnable(self._tap, True)
            return event
        code = Quartz.CGEventGetIntegerValueField(event, Quartz.kCGKeyboardEventKeycode)
        held = Quartz.CGEventGetFlags(event) & sum(MAC_FLAGS.values())
        if code != self._code or held != self._flags:
            return event
        if not Quartz.CGEventGetIntegerValueField(event, Quartz.kCGKeyboardEventAutorepeat):
            threading.Thread(target=self._call, name="jarvis-hotkey-press", daemon=True).start()
        return None

    def _call(self) -> None:
        try:
            self._on_press()
        except Exception:
            log.exception("hotkey handler failed")

    def _run(self) -> None:
        import Quartz

        self._tap = Quartz.CGEventTapCreate(
            Quartz.kCGSessionEventTap,
            Quartz.kCGHeadInsertEventTap,
            Quartz.kCGEventTapOptionDefault,
            Quartz.CGEventMaskBit(Quartz.kCGEventKeyDown),
            self._heard,
            None,
        )
        if self._tap is None:
            self._ready.set()
            return
        source = Quartz.CFMachPortCreateRunLoopSource(None, self._tap, 0)
        self._loop = Quartz.CFRunLoopGetCurrent()
        Quartz.CFRunLoopAddSource(self._loop, source, Quartz.kCFRunLoopCommonModes)
        Quartz.CGEventTapEnable(self._tap, True)
        self._ready.set()
        Quartz.CFRunLoopRun()
        Quartz.CFMachPortInvalidate(self._tap)

    def close(self) -> None:
        if self._loop is not None:
            import Quartz

            Quartz.CFRunLoopStop(self._loop)
        if self._thread is not None:
            self._thread.join(timeout=2.0)


class StopHotkey(Hotkey):  # pragma: no cover
    def __init__(self, on_press: Callable[[], None]) -> None:
        super().__init__(on_press, "s", ("control", "option", "shift"))


class TalkHotkey(Hotkey):  # pragma: no cover
    def __init__(self, on_press: Callable[[], None]) -> None:
        super().__init__(on_press, "j", ("control", "option"))
