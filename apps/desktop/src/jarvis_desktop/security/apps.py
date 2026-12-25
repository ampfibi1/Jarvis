"""Application allowlist.

Apps are identified by a short id (e.g. ``notepad``). Each id maps to a list of
candidate *absolute* executable paths and the process image name its window is
expected to have. Paths may only use a fixed set of environment variables.
PATH is never searched, no shell is used, and callers cannot pass arguments.
"""

from __future__ import annotations

import os
import re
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
    }
)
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


DEFAULT_APPS: dict[str, AppEntry] = {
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
        if not isinstance(proc, str) or not re.fullmatch(PROCESS_NAME_PATTERN, proc):
            raise ValueError(f"app {app_id!r}: 'process' must look like 'name.exe'")
        names = {proc.lower()} | {PureWindowsPath(c).name.lower() for c in candidates}
        if names & BLOCKED_EXECUTABLES:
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


class AppResolver:
    def __init__(self, apps: Mapping[str, AppEntry], env: Mapping[str, str] | None = None):
        self._apps = dict(apps)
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
        Windows, LocalAppData), not in Temp/WindowsApps stubs, not a shell.
        Unknown paths fail closed.
        """
        if not image_path or not _is_absolute(image_path):
            return False
        real = Path(image_path.replace("\\", os.sep)).resolve()
        if real.name.lower() in BLOCKED_EXECUTABLES:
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
            if not path.is_file() or path.suffix.lower() != ".exe":
                continue
            real = path.resolve()
            # Junction/symlink escape check: the real file must remain under
            # one of the allowed roots.
            if not any(real.is_relative_to(root) for root in roots):
                continue
            if any(real.is_relative_to(b) for b in blocked):
                continue
            if real.name.lower() in BLOCKED_EXECUTABLES:
                continue
            return real
        raise AppNotFoundError(app_id)
