"""Programs on Linux: what is installed (.desktop files) and what a process is (/proc)."""

from __future__ import annotations

import os
import re
import shlex
import shutil
import sys
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

_FIELD_CODE = re.compile(r"%[a-zA-Z]")
_VARIABLE = re.compile(r"^[A-Za-z_]\w*=")
# They open a command line, install software or are not for a person to open.
_UNWANTED_CATEGORIES = {"TerminalEmulator", "PackageManager", "ConsoleOnly"}
# These start another program as someone else, or as a command line.
_REFUSED = {"sudo", "su", "pkexec", "doas", "gksu", "kdesu", "run0", "xterm", "x-terminal-emulator"}


_FLATPAK = "flatpak"


@dataclass(frozen=True)
class DesktopEntry:
    file: str
    name: str
    command: tuple[str, ...]
    program: str  # what really starts; for Flatpak the name of the app


def application_dirs(env: Mapping[str, str] | None = None) -> list[Path]:
    env = os.environ if env is None else env
    home = env.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    shared = env.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    more = [
        f"{home}/flatpak/exports/share",
        "/var/lib/flatpak/exports/share",
        "/var/lib/snapd/desktop",
    ]
    found = [Path(d) / "applications" for d in (home, *shared.split(":"), *more) if d]
    return list(dict.fromkeys(found))


def read_entry(file: Path) -> DesktopEntry | None:
    """None for what is not an app that a person opens."""
    values: dict[str, str] = {}
    try:
        lines = file.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    inside = False
    for line in lines:
        if line.startswith("["):
            inside = line.strip() == "[Desktop Entry]"
        elif inside and "=" in line and not line.startswith("#"):
            key, _, value = line.partition("=")
            values.setdefault(key.strip(), value.strip())
    if values.get("Type") != "Application" or not values.get("Name"):
        return None
    if any(values.get(k, "").lower() == "true" for k in ("NoDisplay", "Hidden", "Terminal")):
        return None
    if _UNWANTED_CATEGORIES & set(values.get("Categories", "").split(";")):
        return None
    name = values["Name"].replace("\\s", " ")
    command = _command(values.get("Exec", ""), name)
    program = _program(command)
    if not program:
        return None
    return DesktopEntry(str(file), name, tuple(command), program)


def _command(line: str, name: str) -> list[str]:
    try:
        parts = shlex.split(line.replace("\\\\", "\\"))
    except ValueError:
        return []
    out = []
    for part in parts:
        if part == "%c":
            out.append(name)
        elif _FIELD_CODE.fullmatch(part):  # files and addresses: there are none
            continue
        else:
            out.append(_FIELD_CODE.sub("", part).replace("%%", "%"))
    # Flatpak marks where files would go: @@u %U @@
    return [part for part in out if not re.fullmatch(r"@@\w?", part)]


def _program(command: list[str]) -> str:
    """Looks through `env NAME=value program` and `flatpak run app`. "" if refused."""
    rest = list(command)
    if rest and PurePosixPath(rest[0]).name == "env":
        rest = rest[1:]
        while rest and _VARIABLE.match(rest[0]):
            rest = rest[1:]
        if rest and rest[0].startswith("-"):
            return ""
    if not rest or PurePosixPath(rest[0]).name in _REFUSED:
        return ""
    if PurePosixPath(rest[0]).name == "flatpak":
        apps = [part for part in rest[1:] if not part.startswith("-") and part != "run"]
        return apps[0] if apps else ""
    return rest[0]


def entries(dirs: list[Path] | None = None) -> Iterator[DesktopEntry]:
    """The first file with a name counts, also when it only hides the others."""
    seen: set[str] = set()
    for folder in application_dirs() if dirs is None else dirs:
        for file in sorted(folder.glob("**/*.desktop")):
            known_as = "-".join(file.relative_to(folder).parts)
            if known_as in seen:
                continue
            seen.add(known_as)
            entry = read_entry(file)
            if entry is not None:
                yield entry


def installed() -> list[tuple[str, str, str]]:
    """(name, launch id, program), like the Start menu of Windows."""
    return [(e.name, e.file, e.program) for e in entries()]


def command_of(launch_id: str) -> list[str]:
    file = Path(launch_id)
    entry = read_entry(file) if any(file.is_relative_to(d) for d in application_dirs()) else None
    if entry is None:
        raise FileNotFoundError("this app is not installed any more")
    return list(entry.command)


def name_of(image_path: str) -> str:
    """What the program with this path calls itself; "" if it is not in the menu."""
    parts = image_path.split("/")
    wanted = parts[1] if parts[0] == _FLATPAK else parts[-1]
    found = (e.name for e in entries() if PurePosixPath(e.program).name == wanted)
    return next(found, "")


def process_info(pid: int, proc: Path = Path("/proc")) -> tuple[str, bool | None, str | None]:
    """(lower-case program name, runs as someone else?, full path) of a process.

    "Someone else" is mostly root. None when it cannot be told: JARVIS then stays away."""
    if pid <= 0:
        return "", None, None
    folder = proc / str(pid)
    try:
        status = (folder / "status").read_text(encoding="utf-8", errors="replace")
        ids = next(line for line in status.splitlines() if line.startswith("Uid:")).split()[1:]
    except (OSError, StopIteration):
        return "", None, None
    other = any(int(i) != _own_id() for i in ids)
    try:
        path = os.readlink(folder / "exe").removesuffix(" (deleted)")
    except OSError:
        return "", True if other else None, None
    name = PurePosixPath(path).name.lower()
    if path.startswith("/app/"):
        # Every Flatpak has an /app of its own: the name of the app makes the path its own.
        app = _flatpak_app(folder)
        return name, other, f"{_FLATPAK}/{app}{path}" if app else None
    return name, other, path


def _flatpak_app(folder: Path) -> str:
    try:
        info = (folder / "root" / ".flatpak-info").read_text(encoding="utf-8")
    except OSError:
        return ""
    found = re.search(r"^name=([\w.-]+)$", info, re.MULTILINE)
    return found[1] if found else ""


def _own_id() -> int:
    if sys.platform == "win32":
        return -1
    return os.getuid()


def is_root() -> bool:
    if sys.platform == "win32":
        return False
    return os.geteuid() == 0


def clean_env(env: Mapping[str, str] | None = None) -> dict[str, str]:
    """For programs that JARVIS starts: without what belongs to its own setup file.

    The setup file brings libraries of its own, and other programs would load those."""
    out = dict(os.environ if env is None else env)
    for name in ("LD_LIBRARY_PATH", "LD_PRELOAD"):
        before = out.pop(f"{name}_ORIG", None)
        if before is not None:
            out[name] = before
        elif "_PYI_ARCHIVE_FILE" in out or getattr(sys, "frozen", False):
            out.pop(name, None)
    own = [n for n in out if n.startswith("_PYI_")]
    for name in (*own, "APPDIR", "APPIMAGE", "ARGV0", "OWD", "TCL_LIBRARY", "TK_LIBRARY"):
        out.pop(name, None)
    return out


_SOUND_SETTINGS = (
    ("GNOME", ("gnome-control-center", "sound")),
    ("Cinnamon", ("cinnamon-settings", "sound")),
    ("KDE", ("systemsettings", "kcm_pulseaudio")),
    ("MATE", ("mate-volume-control",)),
    ("", ("pavucontrol",)),
)


def sound_settings(env: Mapping[str, str] | None = None) -> list[str] | None:
    """The command that opens the sound settings of this desktop."""
    env = os.environ if env is None else env
    desktop = env.get("XDG_CURRENT_DESKTOP", "")
    for name, (program, *more) in _SOUND_SETTINGS:
        if name in desktop and (path := shutil.which(program)):
            return [path, *more]
    return None


def session_problem(env: Mapping[str, str] | None = None) -> str | None:
    """Why JARVIS cannot control this desktop, in words for a person."""
    env = os.environ if env is None else env
    if env.get("XDG_SESSION_TYPE") == "wayland" or env.get("WAYLAND_DISPLAY"):
        return (
            "This desktop runs on Wayland, which does not let JARVIS see or control other "
            'programs. Log out, choose a session with "Xorg" or "X11" in its name on the '
            "login screen, then start JARVIS again."
        )
    if not env.get("DISPLAY"):
        return "There is no desktop here. Start JARVIS inside your Linux desktop."
    return None
