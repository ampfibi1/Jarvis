"""The parts of JARVIS for a Mac that need no Mac to be tested."""

from __future__ import annotations

import os
import plistlib
import struct
import sys
from pathlib import Path

import pytest

from jarvis_desktop import languages, sign_in
from jarvis_desktop.ai.prompts import instruction_for
from jarvis_desktop.security import apps, policy
from jarvis_desktop.security.apps import MAC_APPS, AppResolver, is_blocked
from jarvis_desktop.security.catalog import build_catalog
from jarvis_desktop.security.policy import Verdict, decide
from jarvis_desktop.security.scope import scope_of
from jarvis_desktop.tools import mac_apps
from jarvis_desktop.tools.ax import Node, element, outside
from jarvis_desktop.tools.desktop import Rect
from jarvis_desktop.tools.fake import FakeDesktopAdapter
from jarvis_desktop.tools.keys import MAC_KEYS, MAC_MEDIA, VK_CODES, mac_combo
from jarvis_desktop.tools.schemas import KeyboardHotkeyArgs
from jarvis_desktop.voice import mac_say


def hotkey(*keys: str) -> KeyboardHotkeyArgs:
    return KeyboardHotkeyArgs.model_validate({"keys": list(keys)})


# --- keys -------------------------------------------------------------------


def test_every_key_exists_on_a_mac() -> None:
    for key in set(VK_CODES) - set(MAC_MEDIA) - {"ctrl", "alt", "win", "shift"}:
        assert mac_combo([key])[1] in MAC_KEYS, key
    places = [MAC_KEYS[k] for k in MAC_KEYS]
    assert len(places) == len(set(places))


def test_shortcuts_use_the_command_key() -> None:
    assert mac_combo(["ctrl", "c"]) == (("command",), "c")
    assert mac_combo(["ctrl", "shift", "t"]) == (("command", "shift"), "t")
    assert mac_combo(["ctrl", "tab"]) == (("control",), "tab")  # the next tab, there too
    assert mac_combo(["ctrl", "y"]) == (("command", "shift"), "z")
    assert mac_combo(["win"]) == (("command",), "space")
    assert mac_combo(["enter"]) == ((), "enter")


# --- programs ---------------------------------------------------------------


def app(folder: Path, name: str, program: str, **more: object) -> Path:
    inside = folder / f"{name}.app" / "Contents"
    (inside / "MacOS").mkdir(parents=True)
    (inside / "Info.plist").write_bytes(plistlib.dumps({"CFBundleExecutable": program, **more}))
    return inside.parent


def test_apps_are_found_also_one_folder_deeper(tmp_path: Path) -> None:
    notes = app(tmp_path, "Notes", "Notes")
    app(tmp_path / "Utilities", "Terminal", "Terminal")
    app(tmp_path, "Helper", "helper", LSBackgroundOnly=True)
    (tmp_path / "Broken.app").mkdir()
    found = mac_apps.installed([tmp_path, tmp_path / "missing"])
    assert [name for name, _, _ in found] == ["Notes", "Terminal"]
    assert Path(found[0][1]) == notes and Path(found[0][2]).name == "Notes"
    assert mac_apps.command_of(str(notes)) == ["/usr/bin/open", "-a", str(notes)]
    for wrong in (tmp_path / "Gone.app", tmp_path):
        with pytest.raises(FileNotFoundError):
            mac_apps.command_of(str(wrong))


def test_the_catalog_takes_apps_of_a_mac_but_no_command_line() -> None:
    def listed(name: str, program: str) -> tuple[str, str, str]:
        where = f"/Applications/{name}.app"
        return name, where, f"{where}/Contents/MacOS/{program}"

    found = build_catalog(
        [
            listed("TextEdit", "TextEdit"),
            listed("zoom.us", "zoom.us"),
            listed("Terminal", "Terminal"),
            listed("My Tool", "iTerm2"),
            listed("Script Editor", "Script Editor"),
            listed("Automator", "Automator"),
            listed("Keychain Access", "Keychain Access"),
            listed("Saved Script", "applet"),
        ]
    )
    assert set(found) == {"textedit", "zoom-us"}


@pytest.mark.parametrize("name", ["Terminal", "Terminal.app", "Script Editor", "osascript", "zsh"])
def test_command_lines_are_known(name: str) -> None:
    assert is_blocked(name)


def test_the_name_of_a_process_is_one_word() -> None:
    chrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    assert mac_apps.process_name(chrome) == "google-chrome"
    assert mac_apps.bundle_of(chrome) == "/Applications/Google Chrome.app"
    assert mac_apps.bundle_of("/usr/bin/say") is None
    assert mac_apps.process_name("/Applications/微信.app/Contents/MacOS/微信") == "app"


def test_who_owns_a_process() -> None:
    told = struct.pack("=34I", 0, 0, 0, 77, 1, 501, 20, 502, 20, 503, *range(24))
    assert mac_apps.owner_of(told) == (501, 502, 503)
    assert mac_apps.process_info(0) == ("", None, None)


@pytest.mark.skipif(os.name == "nt", reason="paths of a Mac")
def test_only_trusted_places_hold_known_browsers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(apps.sys, "platform", "darwin")
    resolver = AppResolver(MAC_APPS, {})
    assert resolver.is_trusted_image("/Applications/Firefox.app/Contents/MacOS/firefox")
    assert not resolver.is_trusted_image("/Users/me/Downloads/Firefox.app/Contents/MacOS/firefox")


# --- buttons by name ----------------------------------------------------------


def node(role: str, **told: object) -> Node:
    return Node({"AXRole": role, **told}, Rect(10, 10, 60, 30))


def test_controls_are_told_as_on_windows() -> None:
    button = element(node("AXButton", AXTitle="Send", AXEnabled=False), 1)
    assert button is not None and (button.role, button.name) == ("button", "Send")
    assert not button.enabled
    close = element(
        node("AXButton", AXSubrole="AXCloseButton", AXRoleDescription="close button"), 1
    )
    assert close is not None and close.name == "close button"
    box = element(node("AXCheckBox", AXDescription="bold", AXValue=1), 1)
    assert box is not None and (box.name, box.state) == ("bold", "on")
    off = element(node("AXCheckBox", AXDescription="bold", AXValue=0), 1)
    assert off is not None and off.state is None
    tab = element(node("AXRadioButton", AXSubrole="AXTabButton", AXTitle="News", AXValue=1), 1)
    assert tab is not None and (tab.role, tab.state) == ("tab", "selected")
    text = element(node("AXStaticText", AXValue="Hello"), 1)
    assert text is not None and (text.role, text.name) == ("text", "Hello")
    row = element(node("AXRow"), 1, "Invoice March")
    assert row is not None and row.name == "Invoice March"
    assert element(node("AXGroup", AXTitle="x"), 1) is None
    assert element(node("AXButton"), 1) is None  # nothing to recognise it by


def test_passwords_are_never_read() -> None:
    secret = element(node("AXTextField", AXSubrole="AXSecureTextField", AXValue="hunter2"), 1)
    assert secret is not None and secret.value == "(password, hidden)"


def test_what_is_scrolled_away_is_left_out() -> None:
    window = Rect(0, 0, 100, 100)
    assert outside(Rect(0, 100, 50, 120), window)
    assert not outside(Rect(0, 90, 50, 120), window)
    assert not outside(Rect(500, 500, 500, 500), window)  # a group without a size


# --- rules --------------------------------------------------------------------


@pytest.mark.parametrize("name", ["finder", "system-settings", "terminal", "keychain-access"])
def test_programs_that_can_start_anything_need_an_ok_for_every_step(name: str) -> None:
    adapter = FakeDesktopAdapter()
    window = adapter.add_window(name, "x", image_path=f"/System/{name}")
    assert scope_of(adapter, window) is None


def test_keys_that_leave_or_open_anything(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(policy, "_MAC", True)
    for keys in (("ctrl", "win", "q"), ("ctrl", "shift", "q")):
        assert decide("keyboard_hotkey", hotkey(*keys), by_hand=True).verdict is Verdict.DENY
        assert decide("keyboard_hotkey", hotkey(*keys), full_access=True).verdict is Verdict.DENY
    assert decide("keyboard_hotkey", hotkey("ctrl", "space"), by_hand=True).verdict is Verdict.ALLOW
    for keys in (("ctrl", "space"), ("ctrl", "alt", "esc")):
        assert decide("keyboard_hotkey", hotkey(*keys), full_access=True).verdict is Verdict.DENY
    assert decide("keyboard_hotkey", hotkey("ctrl", "b"), full_access=True).verdict is Verdict.ALLOW


def test_the_ai_is_told_that_it_is_a_mac() -> None:
    told = instruction_for("darwin")
    assert "the user's Mac" in told and "Command key" in told
    assert "Windows PC" not in told and "chrome.exe" not in told


# --- the window, the voice, the start ----------------------------------------


def test_the_words_name_a_mac(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")
    say = languages.tr
    assert say("Press Ctrl+Alt+Shift+S, or quit JARVIS in the settings.") == (
        "Press Control+Option+Shift+S, or quit JARVIS in the settings."
    )
    assert say("Windows has no voice for this language yet").startswith("macOS has")
    assert say("JARVIS on this PC") == "JARVIS on this Mac"
    assert say("OPCODE PCs") == "OPCODE PCs"


VOICES = """Albert              en_US    # Hello! My name is Albert.
Alice               it_IT    # Ciao! Mi chiamo Alice.
Daniel              en_GB    # Hello! My name is Daniel.
Eddy (English (US)) en_US    # Hello! My name is Eddy.
Ava (Premium)       en_US    # Hello! My name is Ava.
Lekha               hi_IN    # \u0928\u092e\u0938\u094d\u0924\u0947
Majed               ar_001   # \u0645\u0631\u062d\u0628\u064b\u0627
"""


@pytest.mark.parametrize(
    ("tag", "voice"),
    [
        ("en-US", "Ava (Premium)"),
        ("en-GB", "Daniel"),
        ("en-AU", "Ava (Premium)"),
        ("hi-IN", "Lekha"),
        ("ar-SA", "Majed"),
        ("bn-BD", None),
    ],
)
def test_the_voice_for_a_language(tag: str, voice: str | None) -> None:
    known = mac_say.voices(VOICES)
    assert ("Eddy (English (US))", "en-US") in known
    assert not any(name == "Albert" for name, _ in known)  # a joke
    assert mac_say.best(tag, known) == voice


def test_jarvis_starts_with_the_mac(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    app = "/Applications/JARVIS.app/Contents/MacOS/JARVIS"
    for passing in ("/Volumes/JARVIS", "/private/var/folders/x/AppTranslocation/y/d"):
        monkeypatch.setattr(sys, "executable", f"{passing}/JARVIS.app/Contents/MacOS/JARVIS")
        assert sign_in.program() is None
    monkeypatch.setattr(sys, "executable", app)
    assert not sign_in.is_on()
    sign_in.set_on(True)
    assert sign_in.is_on()
    job = plistlib.loads((tmp_path / "Library/LaunchAgents/com.jarvis.desktop.plist").read_bytes())
    assert job["ProgramArguments"] == [app, "--minimized"] and job["RunAtLoad"]
    sign_in.set_on(False)
    assert not sign_in.is_on()
