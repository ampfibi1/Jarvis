"""Starts JARVIS together with the desktop on Linux. On Windows its installer does this."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def _entry() -> Path:
    folder = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(folder) / "autostart" / "jarvis.desktop"


def program() -> str | None:
    """What to start; None for JARVIS from its source code. An AppImage is one file that
    unpacks itself to another place every time."""
    if sys.platform != "linux" or not getattr(sys, "frozen", False):
        return None
    return os.environ.get("APPIMAGE") or sys.executable


def is_on() -> bool:
    return _entry().exists()


def quoted(path: str) -> str:
    """As the rules for .desktop files want it."""
    for sign in ("\\", '"', "`", "$"):
        path = path.replace(sign, "\\" + sign)
    return '"' + path.replace("\\", "\\\\").replace("%", "%%") + '"'


def set_on(on: bool) -> None:
    entry, start = _entry(), program()
    if not on or start is None:
        entry.unlink(missing_ok=True)
        return
    entry.parent.mkdir(parents=True, exist_ok=True)
    entry.write_text(
        "[Desktop Entry]\nType=Application\nName=JARVIS\n"
        f"Exec={quoted(start)} --minimized\nX-GNOME-Autostart-Delay=5\n",
        encoding="utf-8",
    )
