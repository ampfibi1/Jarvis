"""Unit: SendInput structure layout and encoding helpers (portable checks).

These run on any 64-bit host; they do NOT prove that input reaches a real
Windows desktop (see the Windows manual acceptance steps).
"""

from __future__ import annotations

import ctypes
import struct
import sys
import threading

import pytest

from jarvis_desktop.tools import win32

pytestmark = pytest.mark.skipif(struct.calcsize("P") != 8, reason="64-bit layout only")


def test_input_struct_sizes_match_win64() -> None:
    assert ctypes.sizeof(win32.MOUSEINPUT) == 32
    assert ctypes.sizeof(win32.KEYBDINPUT) == 24
    assert ctypes.sizeof(win32.INPUT) == 40


def test_unicode_inputs_bangla_and_surrogates() -> None:
    text = "আ😀"  # one BMP char + one astral char (surrogate pair)
    inputs = win32.unicode_inputs(text)
    assert len(inputs) == 2 * 3  # 3 UTF-16 units, down+up each
    scans = [i.u.ki.wScan for i in inputs[::2]]
    assert scans == [0x0986, 0xD83D, 0xDE00]
    assert all(i.u.ki.dwFlags & win32.KEYEVENTF_UNICODE for i in inputs)
    assert all(i.u.ki.dwFlags & win32.KEYEVENTF_KEYUP for i in inputs[1::2])


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_alt_tab_holds_alt_until_tab_was_pressed(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[tuple[int, bool]] = []
    monkeypatch.setattr(
        win32.Win32DesktopAdapter,
        "_send",
        lambda _self, inputs: sent.extend(
            (i.u.ki.wVk, bool(i.u.ki.dwFlags & win32.KEYEVENTF_KEYUP)) for i in inputs
        ),
    )
    win32.Win32DesktopAdapter(threading.Event()).press_keys(["alt", "tab"])
    alt, tab = win32.VK_CODES["alt"], win32.VK_CODES["tab"]
    assert sent == [(alt, False), (tab, False), (tab, True), (alt, True)]


def test_vk_input_extended_flag() -> None:
    assert win32.vk_input("left", up=False).u.ki.dwFlags & win32.KEYEVENTF_EXTENDEDKEY
    assert not win32.vk_input("a", up=False).u.ki.dwFlags & win32.KEYEVENTF_EXTENDEDKEY
    assert win32.vk_input("a", up=True).u.ki.dwFlags & win32.KEYEVENTF_KEYUP


def test_negative_wheel_delta_wraps_to_uint32() -> None:
    assert win32.mouse_input(win32.MOUSEEVENTF_WHEEL, -120).u.mi.mouseData == 0xFFFFFF88


def test_adapter_refuses_non_windows() -> None:
    import sys

    if sys.platform == "win32":
        pytest.skip("only meaningful off Windows")
    with pytest.raises(RuntimeError):
        win32.Win32DesktopAdapter(abort=None)


class _User32:
    """Stands in for Windows: nothing here reaches the real mouse or keyboard."""

    def __init__(self, down: tuple[int, ...] = (), swapped: bool = False) -> None:
        self.down, self.swapped = down, swapped

    def GetAsyncKeyState(self, vk: int) -> int:
        return -32768 if vk in self.down else 0

    def GetSystemMetrics(self, index: int) -> int:
        return int(self.swapped) if index == win32.SM_SWAPBUTTON else 0

    def SetCursorPos(self, _x: int, _y: int) -> int:
        return 1


def _adapter(monkeypatch, fake: _User32) -> tuple[win32.Win32DesktopAdapter, list[tuple]]:
    monkeypatch.setattr(win32, "user32", fake, raising=False)
    a = win32.Win32DesktopAdapter.__new__(win32.Win32DesktopAdapter)
    a._abort = threading.Event()
    a.before_pointer = None
    sent: list[tuple] = []

    def note(inputs) -> None:
        for i in inputs:
            mouse = i.type == win32.INPUT_MOUSE
            sent.append(("mouse", i.u.mi.dwFlags) if mouse else ("key", i.u.ki.wVk, i.u.ki.dwFlags))

    a._send = note  # type: ignore[method-assign]
    return a, sent


def test_only_what_is_held_down_is_let_go(monkeypatch) -> None:
    """Letting go of a right button that nobody pressed opens a menu."""
    a, sent = _adapter(monkeypatch, _User32())
    a.release_all()
    assert sent == []
    a, sent = _adapter(monkeypatch, _User32(down=(0x01, 0x11)))
    a.release_all()
    assert sent == [("key", 0x11, win32.KEYEVENTF_KEYUP), ("mouse", win32.MOUSEEVENTF_LEFTUP)]


def test_a_left_click_is_one_for_left_handed_people_too(monkeypatch) -> None:
    a, sent = _adapter(monkeypatch, _User32(swapped=True))
    a.mouse_click(1, 1)
    a.mouse_click(1, 1, "right")
    a.mouse_click(1, 1, "middle")
    assert [flags for _, flags in sent] == [
        win32.MOUSEEVENTF_RIGHTDOWN,
        win32.MOUSEEVENTF_RIGHTUP,
        win32.MOUSEEVENTF_LEFTDOWN,
        win32.MOUSEEVENTF_LEFTUP,
        win32.MOUSEEVENTF_MIDDLEDOWN,
        win32.MOUSEEVENTF_MIDDLEUP,
    ]


def test_half_an_emoji_in_a_window_is_left_out() -> None:
    from jarvis_desktop.text import whole
    from jarvis_desktop.tools.uia import _clean, _tidy, document_text

    assert whole("chat \ud83d") == "chat " and whole("chat 😀") == "chat 😀"
    assert _clean("chat \ud83d") == "chat" and _tidy("a\n\ude00b") == "a\nb"

    def page(units: int) -> str:  # Windows counts an emoji as two and cuts it in half
        return ("😀" * 50).encode("utf-16-le")[: units * 2].decode("utf-16-le", "surrogatepass")

    document_text(page, 21).encode()
