"""Starts JARVIS together with the desktop on Linux and on a Mac. On Windows its installer does
this."""

from __future__ import annotations

import os
import plistlib
import sys
from pathlib import Path


def _entry() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library" / "LaunchAgents" / "com.jarvis.desktop.plist"
    folder = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(folder) / "autostart" / "jarvis.desktop"


def program() -> str | None:
    """What to start; None for JARVIS from its source code. An AppImage is one file that
    unpacks itself to another place every time."""
    if sys.platform == "win32" or not getattr(sys, "frozen", False):
        return None
    if sys.platform == "darwin":
        # Opened from the downloaded disk, or from a copy that macOS made of it: gone next time.
        passing = ("/Volumes/", "/private/var/folders/")
        return None if sys.executable.startswith(passing) else sys.executable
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
    if sys.platform == "darwin":
        job = {"Label": "com.jarvis.desktop", "RunAtLoad": True, "ProcessType": "Interactive"}
        entry.write_bytes(plistlib.dumps({**job, "ProgramArguments": [start, "--minimized"]}))
        return
    entry.write_text(
        "[Desktop Entry]\nType=Application\nName=JARVIS\n"
        f"Exec={quoted(start)} --minimized\nX-GNOME-Autostart-Delay=5\n",
        encoding="utf-8",
    )
