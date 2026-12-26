"""The parts of JARVIS for Linux that need no Linux desktop to be tested."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from jarvis_desktop.ai.prompts import instruction_for
from jarvis_desktop.security import policy
from jarvis_desktop.security.apps import LINUX_APPS, AppEntry, AppResolver, is_blocked
from jarvis_desktop.security.catalog import build_catalog
from jarvis_desktop.security.policy import Verdict, decide
from jarvis_desktop.security.scope import scope_of
from jarvis_desktop.tools import linux_apps
from jarvis_desktop.tools.atspi import Node, Places, element, places
from jarvis_desktop.tools.desktop import DesktopError, Rect
from jarvis_desktop.tools.fake import FakeDesktopAdapter
from jarvis_desktop.tools.keys import KEYSYMS, VK_CODES, keysym_of
from jarvis_desktop.tools.schemas import KeyboardHotkeyArgs
from jarvis_desktop.tools.x11 import plan_typing


def hotkey(*keys: str) -> KeyboardHotkeyArgs:
    return KeyboardHotkeyArgs.model_validate({"keys": list(keys)})


# --- typing -----------------------------------------------------------------


def test_every_key_exists_on_linux() -> None:
    assert set(KEYSYMS) == set(VK_CODES)


def test_characters_become_keysyms() -> None:
    assert [keysym_of(c) for c in "aA\n\té"] == [0x61, 0x41, 0xFF0D, 0xFF09, 0xE9]
    assert keysym_of("আ") == 0x01000986
    assert keysym_of("😀") == 0x0101F600


ROWS = [[0x61, 0x41], [0xFF0D, 0], [0, 0], [0, 0]]  # a A, Enter, two free keys


def test_typing_uses_the_keys_that_are_there() -> None:
    assert plan_typing("aA\r\na", 10, ROWS, [12, 13]) == [
        ({}, [(10, False), (10, True), (11, False), (10, False)])
    ]


def test_other_characters_borrow_a_free_key_and_share_them_in_turns() -> None:
    plan = plan_typing("কaকখগ", 10, ROWS, [12, 13])
    ka, kha, ga = (keysym_of(c) for c in "কখগ")
    assert plan == [
        ({12: ka, 13: kha}, [(12, False), (10, False), (12, False), (13, False)]),
        ({12: ga}, [(12, False)]),
    ]
    with pytest.raises(DesktopError):
        plan_typing("ক", 10, ROWS, [])


# --- apps ---------------------------------------------------------------------


def entry(folder: Path, name: str, **values: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    values = {"Type": "Application", "Name": "Editor", "Exec": "editor %U"} | values
    file = folder / f"{name}.desktop"
    lines = [f"{k}={v}" for k, v in values.items()]
    text = ["[Desktop Entry]", *lines, "[Desktop Action new]", "Name=New", "Exec=evil"]
    file.write_text("\n".join(text), encoding="utf-8")
    return file


@pytest.mark.parametrize(
    ("line", "command", "program"),
    [
        ("editor %U", ("editor",), "editor"),
        ('"/opt/My App/run" --name=%c 100%%', ("/opt/My App/run", "--name=", "100%"), None),
        ("env A=1 B=2 /usr/bin/thing -x", ("env", "A=1", "B=2", "/usr/bin/thing", "-x"), None),
        (
            "/usr/bin/flatpak run --branch=stable --command=gimp org.gimp.GIMP @@u %U @@",
            ("/usr/bin/flatpak", "run", "--branch=stable", "--command=gimp", "org.gimp.GIMP"),
            "org.gimp.GIMP",
        ),
    ],
)
def test_the_command_of_an_app(
    tmp_path: Path, line: str, command: tuple[str, ...], program: str | None
) -> None:
    found = linux_apps.read_entry(entry(tmp_path, "a", Exec=line))
    assert found is not None and found.command == command
    assert program is None or found.program == program


@pytest.mark.parametrize(
    "values",
    [
        {"Exec": "sudo editor"},
        {"Exec": "pkexec /usr/sbin/synaptic"},
        {"Exec": "env -S sh"},
        {"Exec": 'broken "quote'},
        {"Exec": ""},
        {"Terminal": "true"},
        {"NoDisplay": "true"},
        {"Categories": "System;TerminalEmulator;"},
        {"Type": "Link"},
    ],
)
def test_what_is_not_an_app_to_open(tmp_path: Path, values: dict[str, str]) -> None:
    assert linux_apps.read_entry(entry(tmp_path, "a", **values)) is None


def test_the_users_own_file_comes_first_also_when_it_hides_an_app(tmp_path: Path) -> None:
    mine, shared = tmp_path / "mine", tmp_path / "shared"
    entry(mine, "a", NoDisplay="true")
    entry(shared, "a")
    entry(shared, "b", Name="Other")
    assert [e.name for e in linux_apps.entries([mine, shared])] == ["Other"]


def test_only_files_of_the_menu_can_be_opened(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    good = entry(tmp_path / "data" / "applications", "a")
    assert linux_apps.command_of(str(good)) == ["editor"]
    with pytest.raises(FileNotFoundError):
        linux_apps.command_of(str(entry(tmp_path / "downloads", "a")))


@pytest.mark.parametrize(
    "name", ["bash", "python3.13", "python3", "perl5.38.2", "gnome-terminal-server", "Konsole"]
)
def test_command_lines_are_blocked_with_any_version(name: str) -> None:
    assert is_blocked(name)


def test_usual_programs_are_not_blocked() -> None:
    assert not any(map(is_blocked, ["firefox", "gimp-2.10", "libreoffice", "stellarium", "7z"]))


def test_the_catalog_takes_apps_of_linux_but_no_command_line() -> None:
    found = [
        ("Text Editor", "/usr/share/applications/org.gnome.TextEditor.desktop", "org.x.Editor"),
        ("Nice Tool", "/usr/share/applications/tool.desktop", "/usr/bin/python3.12"),
        ("Terminal", "/usr/share/applications/t.desktop", "kgx"),
    ]
    assert set(build_catalog(found)) == {"text-editor"}


@pytest.mark.skipif(sys.platform != "linux", reason="paths of Linux")
def test_browsers_are_opened_from_where_only_root_writes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from jarvis_desktop.security import apps

    monkeypatch.setattr(apps, "_LINUX_ROOTS", (str(tmp_path / "usr"),))
    program = tmp_path / "usr" / "bin" / "browser"
    program.parent.mkdir(parents=True)
    program.write_text("")
    link = tmp_path / "usr" / "snap"
    link.symlink_to(program)
    resolver = AppResolver({"b": AppEntry("b", (str(link),), "browser", True)}, env={})
    assert resolver.resolve_executable("b") == link  # not what it leads to
    assert resolver.is_trusted_image(str(program))
    outside = tmp_path / "home" / "browser"
    outside.parent.mkdir()
    outside.write_text("")
    link.unlink()
    link.symlink_to(outside)
    with pytest.raises(apps.AppNotFoundError):
        resolver.resolve_executable("b")
    assert not resolver.is_trusted_image(str(outside))
    assert all(e.accepts_url for e in LINUX_APPS.values())


# --- processes ------------------------------------------------------------------


@pytest.mark.skipif(os.name == "nt", reason="links as in /proc")
def test_what_a_process_is(tmp_path: Path) -> None:
    def process(pid: int, exe: str, uid: int, flatpak: str = "") -> None:
        folder = tmp_path / str(pid)
        (folder / "root").mkdir(parents=True)
        (folder / "exe").symlink_to(exe)
        (folder / "status").write_text(f"Name:\tx\nUid:\t{uid}\t{uid}\t{uid}\t{uid}\n")
        if flatpak:
            (folder / "root" / ".flatpak-info").write_text(f"[Application]\nname={flatpak}\n")

    me = os.getuid()
    process(1, "/usr/bin/Editor (deleted)", me)
    process(2, "/usr/bin/editor", me + 1)
    process(3, "/app/bin/gimp", me, "org.gimp.GIMP")
    process(4, "/app/bin/gimp", me)
    info = linux_apps.process_info
    assert info(1, tmp_path) == ("editor", False, "/usr/bin/Editor")
    assert info(2, tmp_path)[1] is True
    assert info(3, tmp_path) == ("gimp", False, "flatpak/org.gimp.GIMP/app/bin/gimp")
    assert info(4, tmp_path) == ("gimp", False, None)
    assert info(5, tmp_path) == info(0, tmp_path) == ("", None, None)


def test_other_programs_do_not_get_the_libraries_of_jarvis() -> None:
    env = {
        "PATH": "/usr/bin",
        "LD_LIBRARY_PATH": "/tmp/_MEI1",
        "LD_LIBRARY_PATH_ORIG": "/mine",
        "_PYI_ARCHIVE_FILE": "x",
        "APPDIR": "/tmp/.mount",
    }
    assert linux_apps.clean_env(env) == {"PATH": "/usr/bin", "LD_LIBRARY_PATH": "/mine"}
    del env["LD_LIBRARY_PATH_ORIG"]
    assert linux_apps.clean_env(env) == {"PATH": "/usr/bin"}
    own = {"LD_LIBRARY_PATH": "/mine"}
    assert linux_apps.clean_env(own) == own  # not from a setup file: left alone


def test_wayland_is_said_and_not_half_supported() -> None:
    problem = linux_apps.session_problem
    assert "Wayland" in str(problem({"XDG_SESSION_TYPE": "wayland", "DISPLAY": ":0"}))
    assert "Wayland" in str(problem({"WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0"}))
    assert problem({}) is not None
    assert problem({"DISPLAY": ":0", "XDG_SESSION_TYPE": "x11"}) is None


# --- buttons by name --------------------------------------------------------------


def test_places_counted_from_the_window_are_moved_to_the_screen() -> None:
    window, button = Rect(100, 50, 500, 350), Rect(10, 20, 30, 40)
    titled = Rect(99, 30, 501, 351)  # GTK 3 counts the frame of the window manager too
    assert places(window, titled, False, (0, 0)).rect(button) == button
    in_window = places(window, Rect(0, 0, 350, 250), True, (25, 20))  # GTK 4 with a shadow
    assert in_window.rect(button) == Rect(135, 90, 155, 110)


def test_places_on_a_screen_with_twice_the_size() -> None:
    window = Rect(200, 100, 1000, 700)
    large = places(window, Rect(100, 36, 500, 350), False, (0, 0))
    assert large.rect(Rect(110, 60, 120, 70)) == Rect(220, 120, 240, 140)


def node(role: int, name: str = "", states: tuple[int, ...] = (8, 25)) -> Node:
    bits = sum(1 << s for s in states)
    return Node((":1", "/a"), (0,), role, bits, name, Rect(10, 10, 60, 30))


def test_controls_are_told_as_on_windows() -> None:
    button = element(node(43, "Send"), 1, "", Places(1, 100, 0))
    assert button is not None and (button.role, button.name) == ("button", "Send")
    assert button.rect == Rect(110, 10, 160, 30) and button.enabled
    box = element(node(7, "Remember", (4, 8, 25)), 1, "", Places())
    assert box is not None and box.state == "on"
    grey = element(node(43, "Send", (25,)), 1, "", Places())
    assert grey is not None and not grey.enabled
    assert element(node(39, "Panel"), 1, "", Places()) is None
    assert element(node(43), 1, "", Places()) is None  # nothing to recognise it by


def test_passwords_are_never_read() -> None:
    secret = element(node(40, "Password"), 1, "hunter2", Places())
    assert secret is not None and secret.value == "(password, hidden)"


# --- rules ----------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["nautilus", "gnome-control-center", "python3.12", "electron"])
def test_programs_that_can_start_anything_need_an_ok_for_every_step(name: str) -> None:
    adapter = FakeDesktopAdapter()
    window = adapter.add_window(name, "x", image_path=f"/usr/bin/{name}")
    assert scope_of(adapter, window) is None


def test_the_ai_never_reaches_a_command_line_by_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(policy, "_LINUX", True)
    for keys in (("alt", "f2"), ("ctrl", "alt", "t"), ("alt", "f1"), ("ctrl", "alt", "f3")):
        decision = decide("keyboard_hotkey", hotkey(*keys), full_access=True)
        assert decision.verdict is Verdict.DENY, keys
    assert decide("keyboard_hotkey", hotkey("ctrl", "b"), full_access=True).verdict is Verdict.ALLOW


def test_a_phone_cannot_lock_itself_out(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(policy, "_LINUX", True)
    for keys in (("ctrl", "alt", "f3"), ("ctrl", "alt", "backspace")):
        assert decide("keyboard_hotkey", hotkey(*keys), by_hand=True).verdict is Verdict.DENY
    assert decide("keyboard_hotkey", hotkey("ctrl", "alt", "t"), by_hand=True).verdict is (
        Verdict.ALLOW
    )


def test_the_ai_is_told_which_system_it_is() -> None:
    assert "Windows PC" in instruction_for("win32") and "Linux" not in instruction_for("win32")
    linux = instruction_for("linux")
    assert "Linux PC" in linux and "chrome.exe" not in linux
