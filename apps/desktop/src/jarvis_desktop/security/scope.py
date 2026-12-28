"""What the window in front belongs to: the limits of an OK for a whole task.

The user allows one app, or one website, until the task ends. Everything here is
read from the system and from the browser itself, never from the AI or from the words
on a page. When it is not certain, there is no scope and JARVIS asks for each step.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Literal
from urllib.parse import urlsplit

from jarvis_desktop.security.apps import BROWSER_PROCESSES, is_blocked
from jarvis_desktop.tools.desktop import DesktopAdapter, Program, WindowInfo

# Shows the windows of many Store apps, so it says nothing about which one it is.
FRAME_HOST = "applicationframehost.exe"

# One wrong click here changes the PC, or starts any other program.
_EVERY_STEP = {
    FRAME_HOST,
    # Windows: settings, security, sign-in prompts, the Store, tools
    "systemsettings.exe",
    "systemsettingsadminflows.exe",
    "sechealthui.exe",
    "consent.exe",
    "credentialuibroker.exe",
    "winstore.app.exe",
    "appinstaller.exe",
    "optionalfeatures.exe",
    "useraccountcontrolsettings.exe",
    "taskmgr.exe",
    "msconfig.exe",
    "openwith.exe",
    # The Start menu and its search start anything
    "searchhost.exe",
    "searchapp.exe",
    "startmenuexperiencehost.exe",
    "shellexperiencehost.exe",
    # Other terminals
    "openconsole.exe",
    "alacritty.exe",
    "wezterm-gui.exe",
    "mintty.exe",
    "conemu.exe",
    "conemu64.exe",
    "hyper.exe",
    "tabby.exe",
    "putty.exe",
    "kitty.exe",
    # Mac: settings, passwords, software; what opens anything
    "system-settings",
    "system-preferences",
    "keychain-access",
    "passwords",
    "app-store",
    "activity-monitor",
    "disk-utility",
    "finder",
    "dock",
    "spotlight",
    "controlcenter",
    "notificationcenter",
    "alfred",
    "raycast",
    "shortcuts",
    # Linux: settings, passwords, software
    "gnome-control-center",
    "systemsettings",
    "systemsettings5",
    "cinnamon-settings",
    "xfce4-settings-manager",
    "mate-control-center",
    "lxqt-config",
    "dconf-editor",
    "gnome-tweaks",
    "gnome-software",
    "plasma-discover",
    "synaptic",
    "gdebi-gtk",
    "pamac-manager",
    "snap-store",
    "gparted",
    "gnome-disks",
    "seahorse",
    "kwalletd5",
    "kwalletd6",
    "kwalletmanager5",
    "gcr-prompter",
    "gnome-keyring-daemon",
    "polkit-gnome-authentication-agent-1",
    "polkit-mate-authentication-agent-1",
    "polkit-kde-authentication-agent-1",
    "lxqt-policykit-agent",
    "lxpolkit",
    "ssh-askpass",
    # The desktop itself, its menus and its file windows start anything
    "gnome-shell",
    "cinnamon",
    "plasmashell",
    "krunner",
    "kwin_x11",
    "xfce4-panel",
    "xfce4-appfinder",
    "xfdesktop",
    "mate-panel",
    "lxqt-panel",
    "lxpanel",
    "rofi",
    "dmenu",
    "ulauncher",
    "albert",
    "nautilus",
    "nemo",
    "nemo-desktop",
    "caja",
    "thunar",
    "dolphin",
    "pcmanfm",
    "pcmanfm-qt",
    # One program that shows many different apps
    "electron",
    "webkitwebprocess",
}
# Of these, the ones a person may let JARVIS use with their voice alone: settings, files, the
# desktop, and frames around other apps. The others protect the PC, or start any program.
_ORDINARY = {
    *(FRAME_HOST, "systemsettings.exe", "electron", "webkitwebprocess"),
    *("system-settings", "system-preferences", "finder", "dock", "shortcuts", "app-store"),
    *("gnome-control-center", "systemsettings", "systemsettings5", "cinnamon-settings"),
    *("xfce4-settings-manager", "mate-control-center", "lxqt-config", "gnome-tweaks"),
    *("gnome-shell", "cinnamon", "plasmashell", "kwin_x11", "xfdesktop"),
    *("xfce4-panel", "mate-panel", "lxqt-panel", "lxpanel"),
    *("nautilus", "nemo", "nemo-desktop", "caja", "thunar", "dolphin", "pcmanfm", "pcmanfm-qt"),
}
_INSTALLER = re.compile(r"setup|install|unins|update(r|service)?\.exe$|\.tmp$|^systemproperties")
_DEFAULT_PORTS = {"https": 443, "http": 80}


@dataclass(frozen=True)
class Scope:
    kind: Literal["app", "website"]
    key: tuple[str, ...] = field(repr=False)  # holds a path: never logged or sent
    name: str = field(compare=False)  # what the user is asked about


def scope_of(adapter: DesktopAdapter, win: WindowInfo | None) -> Scope | None:
    """What an OK for the whole task would cover, or None if only a single step can."""
    if win is None or win.pid == os.getpid():  # JARVIS's own window holds its settings
        return None
    program = adapter.program(win)
    if program is None or not program.process or not program.image_path:
        return None
    if program.process in _EVERY_STEP or is_blocked(program.process):
        return None
    if _INSTALLER.search(program.process):
        return None
    who = (program.process, program.image_path.lower())
    if program.process not in BROWSER_PROCESSES:
        return Scope("app", who, _app_name(program))
    pages = {_site(a) for a in adapter.page_addresses(win.hwnd)}
    if len(pages) != 1 or (page := pages.pop()) is None:
        return None
    return Scope("website", (*who, page[0]), page[1])


def guards_the_pc(adapter: DesktopAdapter, win: WindowInfo) -> bool:
    """Security, passwords, installers, command lines and menus that start any program."""
    program = adapter.program(win)
    process = (program.process if program else "") or win.process_name.lower()
    if process in _ORDINARY:
        return False
    return process in _EVERY_STEP or is_blocked(process) or _INSTALLER.search(process) is not None


def place_of(adapter: DesktopAdapter, win: WindowInfo) -> str:
    """The program in front, or the address of the page a browser shows."""
    if win.process_name.lower() not in BROWSER_PROCESSES:
        program = adapter.program(win)
        return (program.process if program else "") or win.process_name.lower()
    return " ".join(adapter.page_addresses(win.hwnd))


def own_pages(
    relay: str | None, port: int, hostnames: tuple[str, ...] = (), address: str = ""
) -> frozenset[str]:
    """Where JARVIS's own page is. There the AI could say OK to its own questions."""
    local = [f"http://{host}:{port}" for host in ("127.0.0.1", "localhost", "[::1]")]
    local.append(f"http://{address}")
    found = [_site(a) for a in (*local, relay or "", *(f"https://{h}" for h in hostnames))]
    return frozenset(site[0] for site in found if site)


def _app_name(program: Program) -> str:
    name = " ".join(program.name.split())
    if not name or name.lower().endswith(".exe"):
        name = program.process.removesuffix(".exe").replace("_", " ").capitalize()
    return name[:40]


def _site(address: str) -> tuple[str, str] | None:
    """(origin, name to show) of a web page."""
    try:
        parts = urlsplit(address)
        port = parts.port or _DEFAULT_PORTS[parts.scheme]
    except (ValueError, KeyError):
        return None
    host = (parts.hostname or "").rstrip(".")
    if not host:
        return None
    name = host if port == _DEFAULT_PORTS[parts.scheme] else f"{host}:{port}"
    if parts.scheme == "http":
        name = f"http://{name}"  # not encrypted, which the user should see
    return f"{parts.scheme}://{host}:{port}", name
