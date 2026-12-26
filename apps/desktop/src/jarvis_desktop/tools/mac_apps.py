"""Programs on a Mac: what is installed (.app folders) and what a process is."""

from __future__ import annotations

import ctypes
import os
import plistlib
import re
import struct
import sys
from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path, PurePosixPath

_OTHER_SIGNS = re.compile(r"[^A-Za-z0-9_.+-]+")

# What macOS shows to ask the person itself: passwords, and what a program may do. Nobody
# but the person at the Mac may answer that.
GUARDS = frozenset(
    {
        "authorizationhost",
        "coreautha",
        "coreauthd",
        "coreservicesuiagent",
        "keychaincircle-notification",
        "localauthenticationremoteservice",
        "loginwindow",
        "screensaverengine",
        "securityagent",
        "tccd",
        "universalaccessauthwarn",
        "usernotificationcenter",
    }
)


def process_name(path: str) -> str:
    """The program's file name as one word in small letters: "google-chrome"."""
    name = _OTHER_SIGNS.sub("-", PurePosixPath(path).name).strip("-").lower()[:64]
    return name if any(c.isalnum() for c in name) else "app"


def bundle_of(path: str) -> str | None:
    """The app that a program is in: /Applications/Safari.app/Contents/MacOS/Safari."""
    parts = PurePosixPath(path).parts
    for n, part in enumerate(parts):
        if part.endswith(".app"):
            return str(PurePosixPath(*parts[: n + 1]))
    return None


def application_dirs() -> list[Path]:
    return [
        Path("/Applications"),
        Path("/System/Applications"),
        Path("/System/Cryptexes/App/System/Applications"),  # Safari
        Path.home() / "Applications",
    ]


def _about(app: Path) -> dict[str, object]:
    try:
        with (app / "Contents" / "Info.plist").open("rb") as f:
            found = plistlib.load(f)
    except (OSError, ValueError, plistlib.InvalidFileException):
        return {}
    return found if isinstance(found, dict) else {}


@lru_cache(maxsize=512)
def name_of(image_path: str) -> str:
    """What the app of this program calls itself; "" if it is not in an app."""
    app = bundle_of(image_path)
    if app is None:
        return ""
    about = _about(Path(app))
    name = about.get("CFBundleDisplayName") or about.get("CFBundleName")
    return str(name or PurePosixPath(app).stem)


def _apps_in(folder: Path, deep: int = 1) -> Iterator[Path]:
    try:
        inside = sorted(folder.iterdir())
    except OSError:
        return
    for entry in inside:
        if entry.name.startswith("."):
            continue
        if entry.suffix == ".app":
            yield entry
        elif deep and entry.is_dir():  # Utilities, and what some makers put around theirs
            yield from _apps_in(entry, deep - 1)


def installed(dirs: list[Path] | None = None) -> list[tuple[str, str, str]]:
    """(name, launch id, program), like the Start menu of Windows."""
    out = []
    for folder in application_dirs() if dirs is None else dirs:
        for app in _apps_in(folder):
            about = _about(app)
            program = about.get("CFBundleExecutable")
            # What works in the background or in the menu bar has no window to work in.
            if not program or str(about.get("LSBackgroundOnly", "0")).lower() in ("1", "true"):
                continue
            # The name of the folder is what the Finder shows.
            out.append((app.stem, str(app), str(app / "Contents" / "MacOS" / str(program))))
    return out


def command_of(launch_id: str, url: str | None = None) -> list[str]:
    app = Path(launch_id)
    if app.suffix != ".app" or not app.is_dir():
        raise FileNotFoundError("this app is not installed any more")
    return ["/usr/bin/open", "-a", str(app), *([url] if url else [])]


_BSDINFO, _BSDINFO_SIZE = 3, 136


@lru_cache(maxsize=1)
def _libproc() -> ctypes.CDLL:
    return ctypes.CDLL("/usr/lib/libproc.dylib", use_errno=True)


def owner_of(data: bytes) -> tuple[int, int, int]:
    """The three user ids in what macOS tells about a process (struct proc_bsdinfo)."""
    # flags, status, xstatus, pid, ppid, uid, gid, ruid, rgid, svuid
    numbers = struct.unpack_from("=10I", data)
    return numbers[5], numbers[7], numbers[9]


def process_info(pid: int) -> tuple[str, bool | None, str | None]:
    """(program name, runs as someone else or guards the Mac?, full path) of a process.

    None when it cannot be told: JARVIS then stays away."""
    if pid <= 0 or sys.platform == "win32":
        return "", None, None
    lib = _libproc()
    room = ctypes.create_string_buffer(4096)
    if lib.proc_pidpath(pid, room, len(room)) <= 0:
        return "", None, None
    path = os.fsdecode(room.value)
    name = process_name(path)
    if name in GUARDS:
        return name, True, path
    about = ctypes.create_string_buffer(_BSDINFO_SIZE)
    size = lib.proc_pidinfo(pid, _BSDINFO, ctypes.c_uint64(0), about, _BSDINFO_SIZE)
    if size != _BSDINFO_SIZE:  # macOS tells this only about the person's own programs
        return name, None, path
    return name, any(owner != os.getuid() for owner in owner_of(about.raw)), path
