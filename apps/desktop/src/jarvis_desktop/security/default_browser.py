"""The browser this person uses, as the system says. JARVIS never picks one for them."""

from __future__ import annotations

import logging
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Mapping
from pathlib import PurePosixPath, PureWindowsPath

from jarvis_desktop.security.apps import BROWSER_PROCESSES, AppEntry

log = logging.getLogger(__name__)

_SHORT = {
    "msedge": "edge",
    "microsoft-edge": "edge",
    "google-chrome": "chrome",
    "brave-browser": "brave",
    "vivaldi-bin": "vivaldi",
}
# Linux: these commands are scripts, and the program behind them has another name.
_STARTS = {
    "google-chrome-stable": "chrome",
    "google-chrome": "chrome",
    "microsoft-edge-stable": "msedge",
    "microsoft-edge": "msedge",
    "vivaldi-stable": "vivaldi-bin",
    "brave-browser-stable": "brave",
    "brave-browser": "brave",
    "chromium-browser": "chromium",
}
_CHOICE = (
    r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice"  # in HKCU
)


def program_in(command: str) -> str:
    """The program of a command line as Windows keeps it: "C:\\x\\y.exe" -flag "%1"."""
    found = re.match(r'\s*(?:"([^"]+)"|(.+?\.exe)(?=\s|$))', command, re.IGNORECASE)
    return (found[1] or found[2]) if found else ""


def browser_at(path: str) -> AppEntry | None:
    """Only a browser that JARVIS knows may be given an address."""
    if path.startswith("/"):
        name = PurePosixPath(path).name
        if name.endswith(".app"):
            process = name.removesuffix(".app").lower().replace(" ", "-")
        else:
            process = _STARTS.get(name, name)
        stem = process
    elif PureWindowsPath(path).is_absolute():
        process = PureWindowsPath(path).name.lower()
        stem = process.removesuffix(".exe")
    else:
        return None
    if process not in BROWSER_PROCESSES:
        return None
    return AppEntry(_SHORT.get(stem, stem), (path,), process, accepts_url=True)


def with_default_browser(
    apps: Mapping[str, AppEntry], found: AppEntry | None, may_add: bool = True
) -> tuple[dict[str, AppEntry], str | None]:
    """The apps with this browser among them, and its id in the list."""
    listed = dict(apps)
    if found is None:
        return listed, None
    for app_id, entry in listed.items():
        if entry.accepts_url and entry.process_name == found.process_name:
            return listed, app_id
    if not may_add or found.app_id in listed:
        return listed, None
    listed[found.app_id] = found
    return listed, found.app_id


def default_browser(ask: Callable[[], str] | None = None) -> AppEntry | None:
    try:
        return browser_at((ask or _ask_system)())
    except Exception as e:  # sites then open all the same, by the system itself
        log.info("default browser unknown", extra={"fields": {"error": type(e).__name__}})
        return None


def _ask_system() -> str:  # pragma: no cover - asks the real system
    if sys.platform == "win32":
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _CHOICE) as key:
            chosen = str(winreg.QueryValueEx(key, "ProgId")[0])
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, rf"{chosen}\shell\open\command") as key:
            return program_in(str(winreg.QueryValueEx(key, "")[0]))
    if sys.platform == "darwin":
        from AppKit import NSWorkspace
        from Foundation import NSURL

        app = NSWorkspace.sharedWorkspace().URLForApplicationToOpenURL_(
            NSURL.URLWithString_("https://example.com/")
        )
        return str(app.path()) if app else ""
    from jarvis_desktop.tools import linux_apps

    name = subprocess.run(
        ["/usr/bin/xdg-settings", "get", "default-web-browser"],
        capture_output=True,
        text=True,
        timeout=2,
        check=False,
        env=linux_apps.clean_env(),
    ).stdout.strip()
    program = next(
        (e.program for e in linux_apps.entries() if PurePosixPath(e.file).name == name), ""
    )
    return shutil.which(program) or program
