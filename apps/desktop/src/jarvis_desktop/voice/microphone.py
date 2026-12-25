"""The microphone that is chosen in Windows, through the sound functions Windows has had
for ever, so nothing more has to be installed."""

from __future__ import annotations

import ctypes
import sys
import threading
import time
from ctypes import wintypes
from typing import Any

from jarvis_desktop.voice.hearing import BYTES, FRAME_MS, RATE

_BUFFERS = 12  # 0.6 s, for when the PC is busy
_ANY_DEVICE = 0xFFFFFFFF
_CALLBACK_EVENT = 0x00050000
_DONE = 1
_IN_USE = 4
_NO_DEVICE = (2, 6)

NOT_ALLOWED = (
    "Windows does not let JARVIS use the microphone. Allow it for desktop apps in the "
    "microphone settings."
)


class MicrophoneError(Exception):
    """``help`` is where the user can change it: "microphone" for the Windows settings."""

    def __init__(self, message: str, help_: str | None = "microphone") -> None:
        super().__init__(message)
        self.help = help_


class _Format(ctypes.Structure):
    _pack_ = 1
    _layout_ = "ms"
    _fields_ = (
        ("tag", wintypes.WORD),
        ("channels", wintypes.WORD),
        ("rate", wintypes.DWORD),
        ("bytes_a_second", wintypes.DWORD),
        ("block", wintypes.WORD),
        ("bits", wintypes.WORD),
        ("extra", wintypes.WORD),
    )


class _Header(ctypes.Structure):
    _fields_ = (
        ("data", ctypes.c_void_p),
        ("length", wintypes.DWORD),
        ("recorded", wintypes.DWORD),
        ("user", ctypes.c_void_p),
        ("flags", wintypes.DWORD),
        ("loops", wintypes.DWORD),
        ("next", ctypes.c_void_p),
        ("reserved", ctypes.c_void_p),
    )


def _libraries() -> tuple[Any, Any]:
    if sys.platform != "win32":
        raise OSError("Windows only")
    winmm, kernel32 = ctypes.WinDLL("winmm"), ctypes.WinDLL("kernel32")
    header = (ctypes.c_void_p, ctypes.POINTER(_Header), wintypes.UINT)
    winmm.waveInOpen.argtypes = (
        ctypes.POINTER(ctypes.c_void_p),
        wintypes.UINT,
        ctypes.POINTER(_Format),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
    )
    for name in ("waveInPrepareHeader", "waveInUnprepareHeader", "waveInAddBuffer"):
        getattr(winmm, name).argtypes = header
    for name in ("waveInStart", "waveInReset", "waveInClose"):
        getattr(winmm, name).argtypes = (ctypes.c_void_p,)
    kernel32.CreateEventW.argtypes = (
        ctypes.c_void_p,
        wintypes.BOOL,
        wintypes.BOOL,
        wintypes.LPCWSTR,
    )
    kernel32.CreateEventW.restype = wintypes.HANDLE
    kernel32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    return winmm, kernel32


def allowed() -> bool:
    """False when the user, or their company, switched the microphone off for JARVIS."""
    if sys.platform != "win32":
        return False
    import winreg

    from jarvis_desktop.tools.package import family_name

    place = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore"
    for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        # Apps from the Store have a switch of their own, all others share one.
        for part in (r"\microphone", rf"\microphone\{family_name() or 'NonPackaged'}"):
            try:
                with winreg.OpenKey(root, place + part) as key:
                    if winreg.QueryValueEx(key, "Value")[0] == "Deny":
                        return False
            except OSError:  # not set: allowed
                continue
    return True


class Microphone:
    """On between ``with`` and its end. ``read`` gives one frame after the other."""

    def __enter__(self) -> Microphone:
        self._winmm, self._kernel32 = _libraries()
        if not allowed():
            raise MicrophoneError(NOT_ALLOWED)
        if not self._winmm.waveInGetNumDevs():
            raise MicrophoneError("No microphone was found. Connect one, then try again.")
        self._lock = threading.Lock()
        self._event = self._kernel32.CreateEventW(None, False, False, None)
        self._handle = ctypes.c_void_p()
        sound = _Format(1, 1, RATE, RATE * 2, 2, 16, 0)
        problem = self._winmm.waveInOpen(
            ctypes.byref(self._handle),
            _ANY_DEVICE,
            ctypes.byref(sound),
            self._event,
            None,
            _CALLBACK_EVENT,
        )
        if problem:
            self._kernel32.CloseHandle(self._event)
            if problem == _IN_USE:
                raise MicrophoneError("Another program is using the microphone alone.")
            if problem in _NO_DEVICE:
                raise MicrophoneError("No microphone was found. Connect one, then try again.")
            raise MicrophoneError(NOT_ALLOWED)
        self._data = [ctypes.create_string_buffer(BYTES) for _ in range(_BUFFERS)]
        self._headers = [_Header(ctypes.addressof(d), BYTES) for d in self._data]
        for h in self._headers:
            self._winmm.waveInPrepareHeader(self._handle, ctypes.byref(h), ctypes.sizeof(h))
            self._winmm.waveInAddBuffer(self._handle, ctypes.byref(h), ctypes.sizeof(h))
        self._next = 0
        self._winmm.waveInStart(self._handle)
        return self

    def read(self) -> bytes:
        h = self._headers[self._next]
        end = time.monotonic() + 2
        while not h.flags & _DONE:
            if time.monotonic() > end:
                raise MicrophoneError("The microphone stopped. Is it still connected?")
            self._kernel32.WaitForSingleObject(self._event, FRAME_MS)
        frame = self._data[self._next].raw[: h.recorded]
        if self._winmm.waveInAddBuffer(self._handle, ctypes.byref(h), ctypes.sizeof(h)):
            raise MicrophoneError("The microphone stopped. Is it still connected?")
        self._next = (self._next + 1) % _BUFFERS
        return frame

    def __exit__(self, *_error: object) -> None:
        self._winmm.waveInReset(self._handle)
        for h in self._headers:
            self._winmm.waveInUnprepareHeader(self._handle, ctypes.byref(h), ctypes.sizeof(h))
        self._winmm.waveInClose(self._handle)
        self._kernel32.CloseHandle(self._event)
