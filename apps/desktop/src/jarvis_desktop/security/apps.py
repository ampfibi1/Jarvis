"""Application allowlist.

Apps are identified by a short id (e.g. ``notepad``). Each id maps to a list of
candidate *absolute* executable paths and the process image name its window is
expected to have. Paths may only use a fixed set of environment variables.
PATH is never searched, no shell is used, and callers cannot pass arguments.
"""

from __future__ import annotations

import os
import re
import sys
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
from typing import Any

from jarvis_desktop.config import ConfigError, read_text
from jarvis_desktop.tools.schemas import APP_ID_PATTERN, PROCESS_NAME_PATTERN

ALLOWED_ENV_VARS = ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")

# Executables that would turn open_application into a shell or script host.
# Refused even if a user adds them to apps.toml.
BLOCKED_EXECUTABLES = frozenset(
    {
        "cmd.exe",
        "powershell.exe",
        "powershell_ise.exe",
        "pwsh.exe",
        "wt.exe",
        "windowsterminal.exe",
        "conhost.exe",
        "wsl.exe",
        "bash.exe",
        "wscript.exe",
        "cscript.exe",
        "mshta.exe",
        "rundll32.exe",
        "regsvr32.exe",
        "msiexec.exe",
        "msbuild.exe",
        "installutil.exe",
        "certutil.exe",
        "bitsadmin.exe",
        "schtasks.exe",
        "reg.exe",
        "regedit.exe",
        "sc.exe",
        "net.exe",
        "netsh.exe",
        "taskkill.exe",
        "python.exe",
        "pythonw.exe",
        "py.exe",
        "pyw.exe",
        "node.exe",
        "java.exe",
        "javaw.exe",
        "explorer.exe",
        "control.exe",
        "mmc.exe",
        "forfiles.exe",
        "runas.exe",
        # Mac
        "terminal",
        "iterm",
        "iterm2",
        "script-editor",
        "automator",
        "automator-application-stub",
        "applet",  # a script that was saved as an app
        "platypus",
        "installer",
        "open",
        # Linux: command lines and what runs scripts, without their version numbers
        "sh",
        "bash",
        "dash",
        "zsh",
        "fish",
        "ksh",
        "csh",
        "tcsh",
        "nu",
        "pwsh",
        "busybox",
        "env",
        "python",
        "pypy",
        "perl",
        "ruby",
        "lua",
        "node",
        "nodejs",
        "java",
        "gjs",
        "gjs-console",
        "wish",
        "tclsh",
        "osascript",
        "mono",
        "wine",
        "wine-preloader",
        "wine64-preloader",
        "xterm",
        "uxterm",
        "urxvt",
        "rxvt",
        "x-terminal-emulator",
        "gnome-terminal",
        "gnome-terminal-server",
        "gnome-console",
        "kgx",
        "ptyxis",
        "ptyxis-agent",
        "konsole",
        "yakuake",
        "xfce4-terminal",
        "mate-terminal",
        "lxterminal",
        "qterminal",
        "deepin-terminal",
        "io.elementary.terminal",
        "cosmic-term",
        "terminator",
        "tilix",
        "guake",
        "terminology",
        "cool-retro-term",
        "alacritty",
        "kitty",
        "wezterm",
        "wezterm-gui",
        "foot",
        "ghostty",
        "st",
        "sakura",
        "tilda",
        "hyper",
        "tabby",
        "warp",
        "tmux",
        "screen",
        "ssh",
        "putty",
        "sudo",
        "su",
        "doas",
        "pkexec",
        "run0",
        "apt",
        "apt-get",
        "dpkg",
        "dnf",
        "rpm",
        "pacman",
        "zypper",
        "systemctl",
    }
)
_VERSION_RE = re.compile(r"[-.\d]+$")


def is_blocked(program: str) -> bool:
    """Whether a program opens a command line or runs scripts, by its file name."""
    name = program.lower().removesuffix(".app").replace(" ", "-")
    return name in BLOCKED_EXECUTABLES or _VERSION_RE.sub("", name) in BLOCKED_EXECUTABLES


# Programs that show websites: what is in front is the website, not the program.
BROWSER_PROCESSES = frozenset(
    {
        "chrome.exe",
        "msedge.exe",
        "firefox.exe",
        "brave.exe",
        "opera.exe",
        "vivaldi.exe",
        "chromium.exe",
        "zen.exe",
        "arc.exe",
        "librewolf.exe",
        "waterfox.exe",
        "floorp.exe",
        "thorium.exe",
        "comet.exe",
        "dia.exe",
        "helium.exe",
        "duckduckgo.exe",
        "iexplore.exe",
        # Mac
        "safari",
        "safari-technology-preview",
        "google-chrome",
        "google-chrome-beta",
        "google-chrome-canary",
        "microsoft-edge",
        "brave-browser",
        "arc",
        "dia",
        "comet",
        "orion",
        "duckduckgo",
        # Linux
        "chrome",
        "msedge",
        "firefox",
        "firefox-bin",
        "firefox-esr",
        "brave",
        "opera",
        "vivaldi",
        "vivaldi-bin",
        "chromium",
        "chromium-browser",
        "zen",
        "zen-bin",
        "librewolf",
        "waterfox",
        "waterfox-bin",
        "floorp",
        "floorp-bin",
        "thorium",
        "thorium-browser",
        "helium",
        "epiphany",
        "epiphany-browser",
        "falkon",
        "konqueror",
        "midori",
        "qutebrowser",
    }
)
# Sub-folders of the allowed roots that may never hold an allowlisted app.
_BLOCKED_SUBDIRS = ("Temp", "Microsoft\\WindowsApps")
_VAR_RE = re.compile(r"%([^%]+)%")


@dataclass(frozen=True)
class AppEntry:
    app_id: str
    candidates: tuple[str, ...]
    process_name: str  # lower-case
    accepts_url: bool = False  # may be launched with one validated https URL


WINDOWS_APPS: dict[str, AppEntry] = {
    e.app_id: e
    for e in (
        # On Windows 11 this stub starts the Store Notepad (different pid), so
        # windows are matched by process name, not by the launched pid.
        AppEntry("notepad", (r"%SystemRoot%\System32\notepad.exe",), "notepad.exe"),
        AppEntry(
            "edge",
            (
                r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe",
                r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe",
            ),
            "msedge.exe",
            accepts_url=True,
        ),
        AppEntry(
            "chrome",
            (
                r"%ProgramFiles%\Google\Chrome\Application\chrome.exe",
                r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe",
                r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe",
            ),
            "chrome.exe",
            accepts_url=True,
        ),
        AppEntry("paint", (r"%SystemRoot%\System32\mspaint.exe",), "mspaint.exe"),
    )
}
# On Linux all other apps come from the menu of the desktop (security/catalog.py). Only
# browsers are here, because only a program that is known may be given an address.
LINUX_APPS: dict[str, AppEntry] = {
    e.app_id: e
    for e in (
        AppEntry("firefox", ("/snap/bin/firefox", "/usr/bin/firefox"), "firefox", True),
        AppEntry("firefox-esr", ("/usr/bin/firefox-esr",), "firefox-esr", True),
        AppEntry(
            "chrome", ("/usr/bin/google-chrome-stable", "/usr/bin/google-chrome"), "chrome", True
        ),
        AppEntry("chromium", ("/usr/bin/chromium", "/usr/bin/chromium-browser"), "chromium", True),
        AppEntry("edge", ("/usr/bin/microsoft-edge-stable",), "msedge", True),
        AppEntry("brave", ("/usr/bin/brave-browser", "/usr/bin/brave"), "brave", True),
    )
}
MAC_APPS: dict[str, AppEntry] = {
    e.app_id: e
    for e in (
        AppEntry(
            "safari",
            ("/Applications/Safari.app", "/System/Cryptexes/App/System/Applications/Safari.app"),
            "safari",
            True,
        ),
        AppEntry("chrome", ("/Applications/Google Chrome.app",), "google-chrome", True),
        AppEntry("firefox", ("/Applications/Firefox.app",), "firefox", True),
        AppEntry("edge", ("/Applications/Microsoft Edge.app",), "microsoft-edge", True),
        AppEntry("brave", ("/Applications/Brave Browser.app",), "brave-browser", True),
    )
}
DEFAULT_APPS = {"win32": WINDOWS_APPS, "darwin": MAC_APPS}.get(sys.platform, LINUX_APPS)
# Only an administrator can put programs there.
_LINUX_ROOTS = ("/usr", "/opt", "/snap")
_MAC_ROOTS = ("/Applications", "/System")


class AppNotAllowedError(LookupError):
    pass


class AppNotFoundError(FileNotFoundError):
    pass


def load_apps(path: Path | None) -> dict[str, AppEntry]:
    """Load the allowlist. A user file *replaces* the defaults entirely."""
    if path is None or not path.exists():
        return dict(DEFAULT_APPS)
    try:
        return _read_apps(tomllib.loads(read_text(path)).get("apps", {}))
    except ConfigError:
        raise
    except ValueError as e:
        raise ConfigError(f"{path.name}: {e}") from None


def _read_apps(listed: Any) -> dict[str, AppEntry]:
    if not isinstance(listed, dict):
        raise ValueError("'apps' must hold sections like [apps.notepad]")
    apps: dict[str, AppEntry] = {}
    for app_id, spec in listed.items():
        if not re.fullmatch(APP_ID_PATTERN, app_id):
            raise ValueError(f"invalid app id in allowlist: {app_id!r}")
        if not isinstance(spec, dict):
            raise ValueError(f"app {app_id!r} must be a section like [apps.{app_id}]")
        candidates = spec.get("paths")
        proc = spec.get("process")
        if (
            not isinstance(candidates, list)
            or not candidates
            or not all(isinstance(c, str) for c in candidates)
        ):
            raise ValueError(f"app {app_id!r}: 'paths' must be a non-empty list of strings")
        ends = "" if all(c.startswith("/") for c in candidates) else ".exe"  # Linux or Windows
        if (
            not isinstance(proc, str)
            or not re.fullmatch(PROCESS_NAME_PATTERN, proc)
            or not proc.lower().endswith(ends)
        ):
            raise ValueError(f"app {app_id!r}: 'process' must look like 'name.exe' or 'name'")
        names = {proc.lower()} | {PureWindowsPath(c).name.lower() for c in candidates}
        if any(map(is_blocked, names)):
            raise ValueError(f"app {app_id!r}: shells/script hosts cannot be allowlisted")
        accepts_url = spec.get("browser", False)
        if not isinstance(accepts_url, bool):
            raise ValueError(f"app {app_id!r}: 'browser' must be true/false")
        unknown = set(spec) - {"paths", "process", "browser"}
        if unknown:
            raise ValueError(
                f"app {app_id!r}: unsupported keys {sorted(unknown)} (no args allowed)"
            )
        apps[app_id] = AppEntry(app_id, tuple(candidates), proc.lower(), accepts_url)
    return apps


def expand(template: str, env: Mapping[str, str]) -> str | None:
    """Expand only allowlisted %VARS%. Returns None if a var is unknown/unset."""
    out = template
    for name in _VAR_RE.findall(template):
        if name not in ALLOWED_ENV_VARS:
            return None
        value = env.get(name)
        if not value:
            return None
        out = out.replace(f"%{name}%", value)
    return out


def _is_absolute(p: str) -> bool:
    return PureWindowsPath(p).is_absolute() if os.name == "nt" else Path(p).is_absolute()


def _is_linux(template: str) -> bool:
    return os.name != "nt" and template.startswith("/")


class AppResolver:
    def __init__(
        self,
        apps: Mapping[str, AppEntry],
        env: Mapping[str, str] | None = None,
        default_browser: str | None = None,
    ):
        self._apps = dict(apps)
        self.default_browser = default_browser
        self._env = env if env is not None else os.environ

    def ids(self) -> list[str]:
        return sorted(self._apps)

    def installed_ids(self) -> list[str]:
        """Allowlisted apps that can really be started on this PC."""
        found = []
        for app_id in self.ids():
            try:
                self.resolve_executable(app_id)
            except AppNotFoundError:
                continue
            found.append(app_id)
        return found

    def browsers(self) -> list[str]:
        """The browsers that can be started, the person's own default one first."""
        found = [a for a in self.installed_ids() if self.entry(a).accepts_url]
        return sorted(found, key=lambda a: a != self.default_browser)

    def entry(self, app_id: str) -> AppEntry:
        try:
            return self._apps[app_id]
        except KeyError:
            raise AppNotAllowedError(app_id) from None

    def allowed_process_names(self) -> frozenset[str]:
        return frozenset(e.process_name for e in self._apps.values())

    def _allowed_roots(self) -> list[Path]:
        roots = []
        for var in ALLOWED_ENV_VARS:
            v = self._env.get(var)
            if v:
                roots.append(Path(v).resolve())
        if os.name != "nt":
            own = _MAC_ROOTS if sys.platform == "darwin" else _LINUX_ROOTS
            roots += [Path(root) for root in own]
        return roots

    def _blocked_dirs(self) -> list[Path]:
        dirs = []
        for var in ("LOCALAPPDATA", "SystemRoot"):
            v = self._env.get(var)
            if v:
                for sub in _BLOCKED_SUBDIRS:
                    dirs.append((Path(v) / sub.replace("\\", os.sep)).resolve())
        return dirs

    def is_trusted_image(self, image_path: str | None) -> bool:
        """True if a running process image lives where allowlisted apps may live.

        Same rule as for launching: under an allowed root (Program Files,
        Windows, LocalAppData; /usr, /opt, /snap), not in Temp/WindowsApps
        stubs, not a shell.
        Unknown paths fail closed.
        """
        if not image_path or not _is_absolute(image_path):
            return False
        real = Path(image_path.replace("\\", os.sep)).resolve()
        if is_blocked(real.name):
            return False
        if not any(real.is_relative_to(root) for root in self._allowed_roots()):
            return False
        return not any(real.is_relative_to(b) for b in self._blocked_dirs())

    def resolve_executable(self, app_id: str) -> Path:
        entry = self.entry(app_id)
        roots = self._allowed_roots()
        blocked = self._blocked_dirs()
        for template in entry.candidates:
            expanded = expand(template, self._env)
            if expanded is None or not _is_absolute(expanded):
                continue
            # Templates use Windows separators; translate on POSIX dev/test hosts.
            path = Path(expanded.replace("\\", os.sep))
            linux = _is_linux(template)
            there = path.is_dir() if path.suffix == ".app" else path.is_file()
            if not there or not (linux or path.suffix.lower() == ".exe"):
                continue
            real = path.resolve()
            # Junction/symlink escape check: the real file must remain under
            # one of the allowed roots.
            if not any(real.is_relative_to(root) for root in roots):
                continue
            if any(real.is_relative_to(b) for b in blocked):
                continue
            if is_blocked(real.name):
                continue
            # A snap is a link to the program "snap", which looks at the name of the link.
            return path if linux else real
        raise AppNotFoundError(app_id)
