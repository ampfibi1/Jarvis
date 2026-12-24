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

from jarvis_desktop.security.apps import BLOCKED_EXECUTABLES

MAX_APPS = 200
# Names that open a command line, change the system, or are not apps at all.
_BLOCKED_NAME_RE = re.compile(
    r"terminal|powershell|power shell|command prompt|\bprompt\b|\bcmd\b|\bshell\b|\bbash\b|"
    r"\bzsh\b|\bwsl\b|ubuntu|debian|\bidle\b|python|node\.?js|\bconsole\b|putty|\bssh\b|"
    r"registry|regedit|\brun\b|task scheduler|services|computer management|group policy|"
    r"local security|event viewer|disk clean|defragment|odbc|iscsi|recovery drive|"
    r"system configuration|system information|control panel|administrative|windows tools|"
    r"uninstall|setup|installer|read ?me|release notes|documentation|\bdocs\b|manual|"
    r"website|web site|on the web|\bhelp\b|\bfaq\b|license|\bsdk\b|debug",
    re.IGNORECASE,
)
_APP_USER_MODEL_ID = re.compile(r'^[^"\x00-\x1f]{1,260}$')


@dataclass(frozen=True)
class InstalledApp:
    app_id: str
    name: str
    launch_id: str  # Windows' AppUserModelID; never sent to the model


def _slug(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    if slug and not slug[0].isalpha():
        slug = "app-" + slug
    return slug[:32].rstrip("-")


def build_catalog(found: Iterable[tuple[str, str, str]]) -> dict[str, InstalledApp]:
    """``found`` holds (display name, launch id, target path or '')."""
    out: dict[str, InstalledApp] = {}
    for name, launch_id, target in sorted(found, key=lambda a: a[0].lower()):
        if len(out) >= MAX_APPS:
            break
        slug = _slug(name)
        if not slug or slug in out or not _APP_USER_MODEL_ID.match(launch_id):
            continue
        if _BLOCKED_NAME_RE.search(name) or "://" in launch_id:
            continue
        # A shortcut's name can say anything: also check what it starts.
        programs = {PureWindowsPath(p).name.lower() for p in (launch_id, target) if p}
        if programs & BLOCKED_EXECUTABLES:
            continue
        suffix = PureWindowsPath(target).suffix.lower()
        if suffix and suffix != ".exe":
            continue  # a document, web page or script, not a program
        out[slug] = InstalledApp(slug, name[:80], launch_id)
    return out
