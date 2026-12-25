"""JARVIS as an app of the Microsoft Store (MSIX).

Windows gives such an app its own copy of the AppData folder, and programs that it starts
would get that copy too: a browser opened by JARVIS would write its history and passwords
there instead of into the person's own profile. So they are started outside the package.
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import webbrowser
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path

NO_PACKAGE = 15700  # APPMODEL_ERROR_NO_PACKAGE
EXTENDED_STARTUPINFO_PRESENT = 0x00080000
PROC_THREAD_ATTRIBUTE_DESKTOP_APP_POLICY = 0x00020012
# The new program and everything it starts is outside the package.
BREAKAWAY = 0x01 | 0x04  # ..._BREAKAWAY_ENABLE_PROCESS_TREE | ..._BREAKAWAY_OVERRIDE


@lru_cache(maxsize=1)
def family_name() -> str | None:
    """What Windows calls the installed package; None for a program of the usual kind."""
    if sys.platform != "win32":
        return None
    ask = ctypes.WinDLL("kernel32").GetCurrentPackageFamilyName
    length = ctypes.c_uint32(0)
    if ask(ctypes.byref(length), None) == NO_PACKAGE:
        return None
    name = ctypes.create_unicode_buffer(length.value)
    return name.value if ask(ctypes.byref(length), name) == 0 else None


def is_packaged() -> bool:
    return family_name() is not None


def start(argv: Sequence[str], cwd: Path | None = None, flags: int = 0) -> int:
    """Start a program without a shell and return its process id."""
    if is_packaged():
        return start_outside(argv, cwd, flags)
    return subprocess.Popen(  # noqa: S603
        list(argv),
        shell=False,
        cwd=cwd,
        close_fds=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=flags,
    ).pid


def open_page(url: str) -> None:
    """In the person's own browser, also from the Store version."""
    if is_packaged():
        start([str(Path(os.environ["SYSTEMROOT"]) / "explorer.exe"), url])
    else:
        webbrowser.open(url)


def start_outside(argv: Sequence[str], cwd: Path | None = None, flags: int = 0) -> int:
    """CreateProcessW with the one attribute that ``subprocess`` cannot pass on."""
    if sys.platform != "win32":
        raise OSError("Windows only")
    from ctypes import wintypes

    class StartupInfo(ctypes.Structure):
        _fields_ = (
            ("cb", wintypes.DWORD),
            ("reserved", wintypes.LPWSTR),
            ("desktop", wintypes.LPWSTR),
            ("title", wintypes.LPWSTR),
            ("numbers", wintypes.DWORD * 8),  # position, size, colours, flags
            ("show", wintypes.WORD),
            ("reserved_size", wintypes.WORD),
            ("reserved_data", ctypes.c_void_p),
            ("handles", wintypes.HANDLE * 3),
            ("attributes", ctypes.c_void_p),
        )

    class ProcessInfo(ctypes.Structure):
        _fields_ = (
            ("process", wintypes.HANDLE),
            ("thread", wintypes.HANDLE),
            ("pid", wintypes.DWORD),
            ("tid", wintypes.DWORD),
        )

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.InitializeProcThreadAttributeList.argtypes = (
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(ctypes.c_size_t),
    )
    k.UpdateProcThreadAttribute.argtypes = (
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.c_size_t,
        ctypes.c_void_p,
        ctypes.c_size_t,
        ctypes.c_void_p,
        ctypes.c_void_p,
    )
    k.DeleteProcThreadAttributeList.argtypes = (ctypes.c_void_p,)
    k.CloseHandle.argtypes = (wintypes.HANDLE,)
    k.CreateProcessW.argtypes = (
        wintypes.LPCWSTR,
        wintypes.LPWSTR,
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.BOOL,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.LPCWSTR,
        ctypes.POINTER(StartupInfo),
        ctypes.POINTER(ProcessInfo),
    )

    size = ctypes.c_size_t()
    k.InitializeProcThreadAttributeList(None, 1, 0, ctypes.byref(size))
    attributes = ctypes.create_string_buffer(size.value)
    if not k.InitializeProcThreadAttributeList(attributes, 1, 0, ctypes.byref(size)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        policy = wintypes.DWORD(BREAKAWAY)
        if not k.UpdateProcThreadAttribute(
            attributes,
            0,
            PROC_THREAD_ATTRIBUTE_DESKTOP_APP_POLICY,
            ctypes.byref(policy),
            ctypes.sizeof(policy),
            None,
            None,
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        startup = StartupInfo(cb=ctypes.sizeof(StartupInfo))
        startup.attributes = ctypes.cast(attributes, ctypes.c_void_p).value
        info = ProcessInfo()
        # The program is named on its own, so no part of the line can be taken for it.
        if not k.CreateProcessW(
            argv[0],
            ctypes.create_unicode_buffer(subprocess.list2cmdline(argv)),
            None,
            None,
            False,  # nothing is inherited, as with close_fds
            flags | EXTENDED_STARTUPINFO_PRESENT,
            None,
            None if cwd is None else str(cwd),
            ctypes.byref(startup),
            ctypes.byref(info),
        ):
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        k.DeleteProcThreadAttributeList(attributes)
    k.CloseHandle(info.thread)
    k.CloseHandle(info.process)
    return int(info.pid)
