"""Win32 desktop adapter (ctypes + mss + Pillow).

Only importable on Windows. The input structures are defined with fixed-width
ctypes so their layout can be unit-tested on any 64-bit host.

UNTESTED ON REAL WINDOWS from the development environment: see
docs/TEST_REPORT.md for the manual acceptance steps that must be run.
"""

from __future__ import annotations

import contextlib
import ctypes
import io
import logging
import os
import sys
import threading
import time
from collections.abc import Callable, Sequence
from ctypes import wintypes
from functools import lru_cache
from pathlib import Path
from typing import Any

from jarvis_desktop.text import whole
from jarvis_desktop.tools import package
from jarvis_desktop.tools.com_worker import ComWorker
from jarvis_desktop.tools.desktop import (
    ActionAbortedError,
    DesktopError,
    ImageFormat,
    MouseButton,
    Picture,
    Program,
    Rect,
    Screenshot,
    UiElement,
    WindowInfo,
)
from jarvis_desktop.tools.keys import EXTENDED_KEYS, MODIFIERS, VK_CODES
from jarvis_desktop.tools.uia import UiaReader

log = logging.getLogger(__name__)

# --------------------------------------------------------------------------
# Input structures (portable layout: fixed-width fields, ULONG_PTR = size_t)
# --------------------------------------------------------------------------

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1

KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004

SM_SWAPBUTTON = 23
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_WHEEL = 0x0800
WHEEL_DELTA = 120

_BUTTON_FLAGS: dict[str, tuple[int, int]] = {
    "left": (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
    "right": (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP),
    "middle": (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP),
}
_BUTTON_VK: dict[MouseButton, int] = {"left": 0x01, "right": 0x02, "middle": 0x04}
_OTHER_HAND: dict[MouseButton, MouseButton] = {"left": "right", "right": "left"}


class MOUSEINPUT(ctypes.Structure):
    _fields_ = (
        ("dx", ctypes.c_int32),
        ("dy", ctypes.c_int32),
        ("mouseData", ctypes.c_uint32),
        ("dwFlags", ctypes.c_uint32),
        ("time", ctypes.c_uint32),
        ("dwExtraInfo", ctypes.c_size_t),
    )


class KEYBDINPUT(ctypes.Structure):
    _fields_ = (
        ("wVk", ctypes.c_uint16),
        ("wScan", ctypes.c_uint16),
        ("dwFlags", ctypes.c_uint32),
        ("time", ctypes.c_uint32),
        ("dwExtraInfo", ctypes.c_size_t),
    )


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = (
        ("uMsg", ctypes.c_uint32),
        ("wParamL", ctypes.c_uint16),
        ("wParamH", ctypes.c_uint16),
    )


class _INPUTUNION(ctypes.Union):
    _fields_ = (("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT))


class INPUT(ctypes.Structure):
    _fields_ = (("type", ctypes.c_uint32), ("u", _INPUTUNION))


def key_input(vk: int = 0, scan: int = 0, flags: int = 0) -> INPUT:
    inp = INPUT(type=INPUT_KEYBOARD)
    inp.u.ki = KEYBDINPUT(wVk=vk, wScan=scan, dwFlags=flags, time=0, dwExtraInfo=0)
    return inp


def mouse_input(flags: int, data: int = 0) -> INPUT:
    inp = INPUT(type=INPUT_MOUSE)
    inp.u.mi = MOUSEINPUT(
        dx=0, dy=0, mouseData=data & 0xFFFFFFFF, dwFlags=flags, time=0, dwExtraInfo=0
    )
    return inp


def unicode_inputs(text: str) -> list[INPUT]:
    """Down/up pairs for each UTF-16 code unit (surrogate pairs included)."""
    raw = text.encode("utf-16-le")
    units = [int.from_bytes(raw[i : i + 2], "little") for i in range(0, len(raw), 2)]
    out: list[INPUT] = []
    for u in units:
        out.append(key_input(scan=u, flags=KEYEVENTF_UNICODE))
        out.append(key_input(scan=u, flags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP))
    return out


def vk_input(key: str, up: bool) -> INPUT:
    flags = KEYEVENTF_KEYUP if up else 0
    if key in EXTENDED_KEYS:
        flags |= KEYEVENTF_EXTENDEDKEY
    return key_input(vk=VK_CODES[key], flags=flags)


# --------------------------------------------------------------------------
# Win32 bindings (Windows only)
# --------------------------------------------------------------------------

if sys.platform == "win32":  # pragma: no cover - exercised only on Windows
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    dwmapi = ctypes.WinDLL("dwmapi")
    shell32 = ctypes.WinDLL("shell32")

    user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
    user32.SendInput.restype = wintypes.UINT
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowTextLengthW.argtypes = (wintypes.HWND,)
    user32.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    user32.GetClassNameW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    user32.GetWindowRect.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.RECT))
    user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.IsWindowVisible.argtypes = (wintypes.HWND,)
    user32.IsIconic.argtypes = (wintypes.HWND,)
    user32.GetWindow.argtypes = (wintypes.HWND, wintypes.UINT)
    user32.GetWindow.restype = wintypes.HWND
    user32.GetWindowLongW.argtypes = (wintypes.HWND, ctypes.c_int)
    user32.GetWindowLongW.restype = wintypes.LONG
    user32.ShowWindow.argtypes = (wintypes.HWND, ctypes.c_int)
    user32.SetForegroundWindow.argtypes = (wintypes.HWND,)
    user32.BringWindowToTop.argtypes = (wintypes.HWND,)
    user32.AttachThreadInput.argtypes = (wintypes.DWORD, wintypes.DWORD, wintypes.BOOL)
    user32.SetCursorPos.argtypes = (ctypes.c_int, ctypes.c_int)
    user32.GetSystemMetrics.argtypes = (ctypes.c_int,)
    user32.GetAsyncKeyState.argtypes = (ctypes.c_int,)
    user32.GetAsyncKeyState.restype = ctypes.c_short
    user32.IsWindow.argtypes = (wintypes.HWND,)
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = (WNDENUMPROC, wintypes.LPARAM)
    user32.EnumChildWindows.argtypes = (wintypes.HWND, WNDENUMPROC, wintypes.LPARAM)
    version = ctypes.WinDLL("version")
    version.GetFileVersionInfoSizeW.argtypes = (wintypes.LPCWSTR, ctypes.c_void_p)
    version.GetFileVersionInfoW.argtypes = (
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
    )
    version.VerQueryValueW.argtypes = (
        ctypes.c_void_p,
        wintypes.LPCWSTR,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(wintypes.UINT),
    )

    kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel32.QueryFullProcessImageNameW.argtypes = (
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    )
    kernel32.GetCurrentThreadId.restype = wintypes.DWORD
    user32.RegisterHotKey.argtypes = (wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT)
    user32.UnregisterHotKey.argtypes = (wintypes.HWND, ctypes.c_int)
    user32.GetMessageW.argtypes = (
        ctypes.POINTER(wintypes.MSG),
        wintypes.HWND,
        wintypes.UINT,
        wintypes.UINT,
    )
    user32.GetMessageW.restype = wintypes.BOOL
    user32.PostThreadMessageW.argtypes = (
        wintypes.DWORD,
        wintypes.UINT,
        wintypes.WPARAM,
        wintypes.LPARAM,
    )

    advapi32.OpenProcessToken.argtypes = (
        wintypes.HANDLE,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.HANDLE),
    )
    advapi32.GetTokenInformation.argtypes = (
        wintypes.HANDLE,
        ctypes.c_int,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
    )

    dwmapi.DwmGetWindowAttribute.argtypes = (
        wintypes.HWND,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
    )

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
TOKEN_QUERY = 0x0008
TOKEN_ELEVATION_CLASS = 20
GW_OWNER = 4
GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
DWMWA_CLOAKED = 14
SW_RESTORE = 9
SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN = 76, 77
SM_CXVIRTUALSCREEN, SM_CYVIRTUALSCREEN = 78, 79
CREATE_NEW_PROCESS_GROUP = 0x00000200
VK_MENU = 0x12
TYPE_CHUNK_UNITS = 32


def set_dpi_awareness() -> str:  # pragma: no cover - Windows only
    """Opt into per-monitor-v2 DPI awareness so all coordinates are physical pixels."""
    try:
        if ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return "per_monitor_v2"
    except AttributeError:
        pass
    try:
        if ctypes.windll.shcore.SetProcessDpiAwareness(2) == 0:
            return "per_monitor"
    except (AttributeError, OSError):
        pass
    return "unchanged"


def is_process_elevated() -> bool:  # pragma: no cover - Windows only
    return bool(ctypes.windll.shell32.IsUserAnAdmin())


def always_elevated() -> bool:  # pragma: no cover - Windows only
    """Every program of this Windows account runs as administrator: the account named
    Administrator, or User Account Control is off. Then there is no normal way to start."""
    token, kind, size = wintypes.HANDLE(), wintypes.DWORD(), wintypes.DWORD()
    if not advapi32.OpenProcessToken(
        kernel32.GetCurrentProcess(), TOKEN_QUERY, ctypes.byref(token)
    ):
        return False
    try:
        elevation_type, not_split = 18, 1
        advapi32.GetTokenInformation(
            token, elevation_type, ctypes.byref(kind), 4, ctypes.byref(size)
        )
        return is_process_elevated() and kind.value == not_split
    finally:
        kernel32.CloseHandle(token)


def _process_info(pid: int) -> tuple[str, bool | None, str | None]:  # pragma: no cover
    """Return (lower-case image basename, elevated?, full image path) for a pid."""
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return "", None, None
    try:
        size = wintypes.DWORD(1024)
        buf = ctypes.create_unicode_buffer(size.value)
        name = ""
        image_path: str | None = None
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            image_path = buf.value
            name = Path(image_path).name.lower()
        token = wintypes.HANDLE()
        elevated: bool | None = None
        if advapi32.OpenProcessToken(handle, TOKEN_QUERY, ctypes.byref(token)):
            try:
                value = wintypes.DWORD()
                ret = wintypes.DWORD()
                if advapi32.GetTokenInformation(
                    token,
                    TOKEN_ELEVATION_CLASS,
                    ctypes.byref(value),
                    ctypes.sizeof(value),
                    ctypes.byref(ret),
                ):
                    elevated = bool(value.value)
            finally:
                kernel32.CloseHandle(token)
        return name, elevated, image_path
    finally:
        kernel32.CloseHandle(handle)


@lru_cache(maxsize=64)
def _file_description(path: str) -> str:  # pragma: no cover - Windows only
    """What a program calls itself, for example "Google Chrome"; "" if it does not say."""
    size = version.GetFileVersionInfoSizeW(path, None)
    data = ctypes.create_string_buffer(size or 1)
    if not size or not version.GetFileVersionInfoW(path, 0, size, data):
        return ""
    found, length = ctypes.c_void_p(), wintypes.UINT()

    def query(name: str) -> bool:
        return bool(
            version.VerQueryValueW(data, name, ctypes.byref(found), ctypes.byref(length))
            and length.value
        )

    if not query("\\VarFileInfo\\Translation"):
        return ""
    language, codepage = (ctypes.c_uint16 * 2).from_address(found.value or 0)
    if not query(f"\\StringFileInfo\\{language:04x}{codepage:04x}\\FileDescription"):
        return ""
    return ctypes.wstring_at(found.value or 0, length.value).rstrip("\0").strip()


class Win32DesktopAdapter:  # pragma: no cover - exercised only on Windows
    name = "win32"

    def __init__(self, abort: Any) -> None:
        if sys.platform != "win32":
            raise RuntimeError("Win32DesktopAdapter requires Windows")
        self._abort = abort
        self._com = ComWorker()
        self._uia = UiaReader(self._com)
        # Called with the target before every mouse move (the water ball steps aside).
        self.before_pointer: Callable[[int, int], None] | None = None

    # -- helpers ---------------------------------------------------------
    def _check_abort(self) -> None:
        if self._abort.is_set():
            raise ActionAbortedError("emergency stop is active")

    def _send(self, inputs: Sequence[INPUT]) -> None:
        if not inputs:
            return
        arr = (INPUT * len(inputs))(*inputs)
        sent = user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))
        if sent != len(inputs):
            raise DesktopError(f"SendInput delivered {sent}/{len(inputs)} events")

    def _window_info(self, hwnd: int) -> WindowInfo:
        length = user32.GetWindowTextLengthW(hwnd)
        tbuf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, tbuf, length + 1)
        cbuf = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, cbuf, 256)
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        proc, elevated, image_path = _process_info(pid.value)
        return WindowInfo(
            hwnd=int(hwnd),
            title=whole(tbuf.value),
            class_name=cbuf.value,
            pid=int(pid.value),
            process_name=proc,
            rect=Rect(rect.left, rect.top, rect.right, rect.bottom),
            is_elevated=elevated,
            image_path=image_path,
        )

    def _is_listable(self, hwnd: int) -> bool:
        if not user32.IsWindowVisible(hwnd) or user32.GetWindow(hwnd, GW_OWNER):
            return False
        if user32.GetWindowLongW(hwnd, GWL_EXSTYLE) & WS_EX_TOOLWINDOW:
            return False
        if user32.GetWindowTextLengthW(hwnd) == 0:
            return False
        cloaked = ctypes.c_int(0)
        dwmapi.DwmGetWindowAttribute(
            hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked)
        )
        return cloaked.value == 0

    # -- DesktopAdapter --------------------------------------------------
    def virtual_screen(self) -> Rect:
        left = user32.GetSystemMetrics(SM_XVIRTUALSCREEN)
        top = user32.GetSystemMetrics(SM_YVIRTUALSCREEN)
        width = user32.GetSystemMetrics(SM_CXVIRTUALSCREEN)
        height = user32.GetSystemMetrics(SM_CYVIRTUALSCREEN)
        return Rect(left, top, left + width, top + height)

    def monitors(self) -> list[Rect]:
        import mss

        with mss.mss() as sct:
            return [
                Rect(m["left"], m["top"], m["left"] + m["width"], m["top"] + m["height"])
                for m in sct.monitors[1:]
            ]

    def picture(
        self, monitor: int = 0, max_width: int = 1600, unless: bytes = b""
    ) -> Picture | None:
        import mss
        from PIL import Image

        with mss.mss() as sct:
            if monitor >= len(sct.monitors):
                raise DesktopError("no such monitor")
            mon = sct.monitors[monitor]
            shot = sct.grab(mon)
            raw = bytes(shot.bgra)
        if raw == unless:
            return None
        img = Image.frombytes("RGB", shot.size, raw, "raw", "BGRX")
        scale = 1.0
        if img.width > max_width:
            scale = max_width / img.width
            img = img.resize((max_width, round(img.height * scale)), Image.Resampling.LANCZOS)
        return Picture(img, mon["left"], mon["top"], monitor, scale, raw)

    def capture(
        self, monitor: int = 0, max_width: int = 1600, fmt: ImageFormat = "png"
    ) -> Screenshot:
        shot = self.picture(monitor, max_width)
        if shot is None:
            raise DesktopError("there is no picture of the screen")
        img = shot.image
        buf = io.BytesIO()
        if fmt == "jpeg":
            img.save(buf, format="JPEG", quality=70, optimize=False)
        else:
            img.save(buf, format="PNG")
        return Screenshot(
            buf.getvalue(),
            img.width,
            img.height,
            shot.origin_x,
            shot.origin_y,
            monitor,
            shot.scale,
            mime=f"image/{fmt}",
        )

    def capture_region(
        self, left: int, top: int, width: int, height: int, enlarge: int = 1
    ) -> Screenshot:
        import mss
        from PIL import Image

        with mss.mss() as sct:
            shot = sct.grab({"left": left, "top": top, "width": width, "height": height})
            img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        if enlarge > 1:
            size = (img.width * enlarge, img.height * enlarge)
            img = img.resize(size, Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=75)
        scale = float(enlarge)
        return Screenshot(buf.getvalue(), img.width, img.height, left, top, 0, scale, "image/jpeg")

    def active_window(self) -> WindowInfo | None:
        hwnd = user32.GetForegroundWindow()
        return self._window_info(hwnd) if hwnd else None

    def list_windows(self) -> list[WindowInfo]:
        hwnds: list[int] = []

        def _collect(hwnd: int, _lparam: int) -> bool:
            if self._is_listable(hwnd):
                hwnds.append(hwnd)
            return True

        # Keep a reference to the ctypes callback for the duration of the call.
        callback = WNDENUMPROC(_collect)
        user32.EnumWindows(callback, 0)
        return [self._window_info(h) for h in hwnds]

    def program(self, win: WindowInfo) -> Program | None:
        process, path, title = win.process_name, win.image_path, ""
        if win.class_name == "ApplicationFrameWindow":
            # Windows draws this window for a Store app, whose own window is inside.
            inside: set[int] = set()

            def _collect(hwnd: int, _lparam: int) -> bool:
                name = ctypes.create_unicode_buffer(64)
                user32.GetClassNameW(hwnd, name, 64)
                if name.value == "Windows.UI.Core.CoreWindow":
                    pid = wintypes.DWORD()
                    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                    inside.add(pid.value)
                return True

            callback = WNDENUMPROC(_collect)
            user32.EnumChildWindows(win.hwnd, callback, 0)
            if len(inside) != 1:
                return None
            process, _elevated, path = _process_info(inside.pop())
            title = win.title
        if not path:
            return None
        name = _file_description(path)
        if title and (not name or name.lower().endswith(".exe")):
            name = title
        return Program(process, path, name)

    def page_addresses(self, hwnd: int) -> list[str]:
        try:
            return self._uia.page_addresses(hwnd)
        except Exception as e:  # unknown: JARVIS then asks for every step
            log.info("page address unavailable", extra={"fields": {"error": type(e).__name__}})
            return []

    def focus_window(self, hwnd: int, timeout_s: float = 2.0) -> bool:
        if not user32.IsWindow(hwnd):
            return False
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, SW_RESTORE)

        def focused() -> bool:
            deadline = time.monotonic() + min(timeout_s, 1.0)
            while time.monotonic() < deadline:
                if user32.GetForegroundWindow() == hwnd:
                    return True
                time.sleep(0.05)
            return bool(user32.GetForegroundWindow() == hwnd)

        user32.SetForegroundWindow(hwnd)
        if focused():
            return True
        # A synthetic ALT tap counts as "last input" and usually lifts the
        # foreground lock (same approach as pywinauto/AutoHotkey).
        self._send([key_input(vk=VK_MENU), key_input(vk=VK_MENU, flags=KEYEVENTF_KEYUP)])
        user32.SetForegroundWindow(hwnd)
        if focused():
            return True
        fg = user32.GetForegroundWindow()
        fg_tid = user32.GetWindowThreadProcessId(fg, None) if fg else 0
        our_tid = kernel32.GetCurrentThreadId()
        if fg_tid and fg_tid != our_tid:
            user32.AttachThreadInput(our_tid, fg_tid, True)
            try:
                user32.BringWindowToTop(hwnd)
                user32.SetForegroundWindow(hwnd)
            finally:
                user32.AttachThreadInput(our_tid, fg_tid, False)
        return focused()

    def launch(self, exe: Path, url: str | None = None) -> int:
        # Absolute, allowlisted path; no shell, no PATH lookup. The only argument
        # ever passed is one pre-validated https:// URL (cannot start with "-").
        argv = [str(exe)] if url is None else [str(exe), url]
        return package.start(argv, cwd=exe.parent, flags=CREATE_NEW_PROCESS_GROUP)

    def launch_app(self, launch_id: str) -> None:
        # ``launch_id`` comes from Windows' own app list (installed_apps), never
        # from the model. Explorer is how the Start menu opens every kind of app.
        explorer = Path(os.environ["SYSTEMROOT"]) / "explorer.exe"
        package.start([str(explorer), f"shell:AppsFolder\\{launch_id}"])

    def installed_apps(self) -> list[tuple[str, str, str]]:
        """(name, launch id, target path) of everything in the Start menu."""

        def collect() -> list[tuple[str, str, str]]:
            sys.coinit_flags = 0  # type: ignore[attr-defined]
            import comtypes.client

            shell = comtypes.client.CreateObject("Shell.Application", dynamic=True)
            items = shell.NameSpace("shell:AppsFolder").Items()
            found = []
            for i in range(items.Count):
                item = items.Item(i)
                target = item.ExtendedProperty("System.Link.TargetParsingPath")
                found.append((str(item.Name), str(item.Path), str(target or "")))
            return found

        return self._com.call(collect, timeout_s=30)

    def read_controls(self, hwnd: int, limit: int = 250) -> list[UiElement]:
        return self._uia.read(hwnd, limit)

    def ui_elements(self, hwnd: int, limit: int = 250) -> list[UiElement]:
        """Controls of a window, or nothing if the program does not answer."""
        try:
            return self.read_controls(hwnd, limit)
        except Exception as e:
            log.info("ui elements unavailable", extra={"fields": {"error": type(e).__name__}})
            return []

    def window_text(self, hwnd: int, limit: int) -> str:
        """All text of a window, or "" if the program does not tell."""
        try:
            return self._uia.text(hwnd, limit)
        except Exception as e:
            log.info("window text unavailable", extra={"fields": {"error": type(e).__name__}})
            return ""

    def mouse_move(self, x: int, y: int) -> None:
        self._check_abort()
        if self.before_pointer is not None:
            self.before_pointer(x, y)
        if not user32.SetCursorPos(x, y):
            raise DesktopError("SetCursorPos failed")

    def mouse_click(self, x: int, y: int, button: MouseButton = "left", count: int = 1) -> None:
        # Windows swaps what is sent as well when the buttons are set for the left hand.
        if user32.GetSystemMetrics(SM_SWAPBUTTON):
            button = _OTHER_HAND.get(button, button)
        down, up = _BUTTON_FLAGS[button]
        self.mouse_move(x, y)
        for _ in range(count):
            self._check_abort()
            self._send([mouse_input(down), mouse_input(up)])

    def mouse_scroll(self, x: int, y: int, notches: int) -> None:
        self.mouse_move(x, y)
        step = WHEEL_DELTA if notches > 0 else -WHEEL_DELTA
        for _ in range(abs(notches)):
            self._check_abort()
            self._send([mouse_input(MOUSEEVENTF_WHEEL, step)])
            time.sleep(0.02)

    def type_text(self, text: str) -> None:
        inputs = unicode_inputs(text)
        chunk = TYPE_CHUNK_UNITS * 2
        for i in range(0, len(inputs), chunk):
            self._check_abort()
            self._send(inputs[i : i + chunk])
            time.sleep(0.005)

    def press_keys(self, keys: Sequence[str]) -> None:
        self._check_abort()
        pressed: list[str] = []
        try:
            for k in keys:
                self._send([vk_input(k, up=False)])
                pressed.append(k)
        finally:
            # Always release in reverse order, even on error/abort.
            self._send([vk_input(k, up=True) for k in reversed(pressed)])

    def set_indicator(self, text: str | None) -> None:
        # Visible marker in the agent's console title (and taskbar) while the AI
        # or a remote human is driving input.
        title = "JARVIS agent" if not text else f"JARVIS agent - {text}"
        ctypes.windll.kernel32.SetConsoleTitleW(title)

    def release_all(self) -> None:
        # Only what is down: letting go of an unpressed right button opens a menu.
        def down(vk: int) -> bool:
            return bool(user32.GetAsyncKeyState(vk) & 0x8000)

        ups = [vk_input(k, up=True) for k in sorted(MODIFIERS) if down(VK_CODES[k])]
        ups += [mouse_input(_BUTTON_FLAGS[b][1]) for b, vk in _BUTTON_VK.items() if down(vk)]
        with contextlib.suppress(DesktopError):
            self._send(ups)


# --------------------------------------------------------------------------
# Global emergency-stop hotkey
# --------------------------------------------------------------------------

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
STOP_HOTKEY_LABEL = "Ctrl+Alt+Shift+S"
TALK_HOTKEY_LABEL = "Ctrl+Alt+J"


class Hotkey:  # pragma: no cover - Windows only
    """Keys that work in any program.

    Runs its own thread with a Win32 message loop. ``on_press`` is called there.
    """

    _ID = 0x4A53  # arbitrary; each thread has its own

    def __init__(self, on_press: Callable[[], None], key: str, mods: int) -> None:
        self._on_press = on_press
        self._key, self._mods = ord(key), mods | MOD_NOREPEAT
        self._thread: threading.Thread | None = None
        self._thread_id = 0
        self._ready = threading.Event()
        self._registered = False

    def start(self, timeout_s: float = 2.0) -> bool:
        """False when another program has these keys."""
        self._thread = threading.Thread(target=self._run, name="jarvis-hotkey", daemon=True)
        self._thread.start()
        self._ready.wait(timeout_s)
        return self._registered

    def _run(self) -> None:
        self._thread_id = int(kernel32.GetCurrentThreadId())
        self._registered = bool(user32.RegisterHotKey(None, self._ID, self._mods, self._key))
        self._ready.set()
        if not self._registered:
            return
        msg = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY and msg.wParam == self._ID:
                    try:
                        self._on_press()
                    except Exception:
                        log.exception("hotkey handler failed")
        finally:
            user32.UnregisterHotKey(None, self._ID)

    def close(self) -> None:
        if self._registered and self._thread_id:
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        if self._thread is not None:
            self._thread.join(timeout=2.0)


class StopHotkey(Hotkey):  # pragma: no cover - Windows only
    """Latches the emergency stop from any app. It only ever *stops*; resuming still
    needs an authenticated command."""

    def __init__(self, on_press: Callable[[], None]) -> None:
        super().__init__(on_press, "S", MOD_CONTROL | MOD_ALT | MOD_SHIFT)


class TalkHotkey(Hotkey):  # pragma: no cover - Windows only
    def __init__(self, on_press: Callable[[], None]) -> None:
        super().__init__(on_press, "J", MOD_CONTROL | MOD_ALT)
