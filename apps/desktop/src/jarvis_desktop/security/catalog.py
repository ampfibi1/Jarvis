"""Apps found in the Start menu, beyond the built-in allowlist.

The model only ever picks an id from this list; the agent looks up the real app
itself, and the AI needs the user's approval the first time it opens one.
Terminals, script hosts and system tools are never listed.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import PureWindowsPath

from jarvis_desktop.security.apps import is_blocked
from jarvis_desktop.text import whole

MAX_APPS = 200
# Names that open a command line, change the system, or are not apps at all.
_BLOCKED_NAME_RE = re.compile(
    r"terminal|powershell|power shell|command prompt|\bprompt\b|\bcmd\b|\bshell\b|\bbash\b|"
    r"\bzsh\b|\bwsl\b|ubuntu|debian|\bidle\b|python|node\.?js|\bconsole\b|putty|\bssh\b|"
    r"registry|regedit|\brun\b|task scheduler|services|computer management|group policy|"
    r"local security|event viewer|disk clean|defragment|odbc|iscsi|recovery drive|"
    r"system configuration|system information|control panel|administrative|windows tools|"
    r"uninstall|setup|installer|read ?me|release notes|documentation|\bdocs\b|manual|"
    r"keychain|disk utility|migration assistant|script editor|automator|\biterm|\bwarp\b|"
    r"website|web site|on the web|\bhelp\b|\bfaq\b|license|\bsdk\b|debug",
    re.IGNORECASE,
)
_APP_USER_MODEL_ID = re.compile(r'^[^"\x00-\x1f]{1,260}$')


@dataclass(frozen=True)
class InstalledApp:
    app_id: str
    name: str
    launch_id: str  # Windows' AppUserModelID or a .desktop file; never sent to the model


# An uninstaller, also where its name is not in English.
_UNINSTALLER_RE = re.compile(r"^unins", re.IGNORECASE)


# An id may name its folder by number. These are inside Windows itself.
_WINDOWS_FOLDERS = {
    "{1ac14e77-02e7-4e5d-b744-2eb1ae5198b7}",  # System32
    "{d65231b0-b2f1-4857-a4ce-a8e7c6ea7d27}",  # SysWOW64
    "{f38bf404-1d43-42f2-9305-67de0b28fc23}",  # Windows
}


def _latin_name(name: str, launch_id: str, target: str) -> str:
    """What the id of an app is made of: its name, or its program if the name is all in
    another script. Empty for the tools of Windows and for what cannot be told."""
    if re.search(r"[a-z]", name, re.IGNORECASE) or not any(c.isalpha() for c in name):
        return name
    path = target or launch_id
    if path.lower().endswith(".exe"):
        program = PureWindowsPath(path)
        folders = [p.lower() for p in program.parts]
        if folders[0] in _WINDOWS_FOLDERS or "windows" in folders[1:2]:
            return ""
        found = program.stem
    elif not target and "!" in launch_id:  # a Store app: Publisher.Name_hash!App
        found = launch_id.split("!")[0].split("_")[0].rpartition(".")[2]
    else:
        return ""
    return "" if _BLOCKED_NAME_RE.search(found) else found


# What Windows calls these is the same in every language of Windows.
_OF_WINDOWS = {
    "microsoft.windows.explorer": "file-explorer",
    "windows.immersivecontrolpanel": "settings",
    "microsoft.windowscalculator": "calculator",
    "microsoft.windowsnotepad": "notepad",
    "microsoft.paint": "paint",
    "microsoft.windowscamera": "camera",
    "microsoft.windowsalarms": "clock",
    "microsoft.windowsstore": "microsoft-store",
    "microsoft.windows.photos": "photos",
    "microsoft.onedrive.photos": "photos",
    "microsoft.windowssoundrecorder": "sound-recorder",
    "microsoft.screensketch": "snipping-tool",
    "microsoft.zunemusic": "media-player",
}


def _slug(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower().replace("+", "-plus-")).strip("-")
    if slug and not slug[0].isalpha():
        slug = "app-" + slug
    return slug[:32].rstrip("-")


def build_catalog(found: Iterable[tuple[str, str, str]]) -> dict[str, InstalledApp]:
    """``found`` holds (display name, launch id, target path or '')."""
    out: dict[str, InstalledApp] = {}
    for name, launch_id, target in sorted(found, key=lambda a: a[0].lower()):
        if len(out) >= MAX_APPS:
            break
        own = _OF_WINDOWS.get(re.split(r"[_!]", launch_id.lower(), maxsplit=1)[0])
        slug = own or _slug(_latin_name(name, launch_id, target))
        if not slug or slug in out or not _APP_USER_MODEL_ID.match(launch_id):
            continue
        if _BLOCKED_NAME_RE.search(name) or "://" in launch_id:
            continue
        # A shortcut's name can say anything: also check what it starts.
        programs = {PureWindowsPath(p).name.lower() for p in (launch_id, target) if p}
        if any(map(is_blocked, programs)) or any(map(_UNINSTALLER_RE.search, programs)):
            continue
        suffix = PureWindowsPath(target).suffix.lower()
        if suffix and suffix != ".exe" and not launch_id.endswith((".desktop", ".app")):
            continue  # a document, web page or script, not a program
        out[slug] = InstalledApp(slug, whole(name)[:80], launch_id)
    return out
