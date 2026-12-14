"""Unit: SendInput structure layout and encoding helpers (portable checks).

These run on any 64-bit host; they do NOT prove that input reaches a real
Windows desktop (see the Windows manual acceptance steps).
"""

from __future__ import annotations

import ctypes
import struct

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
