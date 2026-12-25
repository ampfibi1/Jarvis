"""JARVIS as an app of the Microsoft Store (MSIX).

Windows gives such an app its own copy of the AppData folder. Programs that it starts the
ordinary way are outside the package and use the person's own folders; the build on GitHub
checks that (try_msix.ps1). A browser would else keep its passwords in the package.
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
