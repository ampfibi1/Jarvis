"""What the window, the ball and the voice on Linux decide, without a Linux desktop."""

from __future__ import annotations

import socket
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image, ImageDraw

from jarvis_desktop import languages, sign_in
from jarvis_desktop.overlay_x11 import main_area, rows_of
from jarvis_desktop.tools.linux_apps import sound_settings
from jarvis_desktop.voice import speech_dispatcher as sd

LEFT, RIGHT = (0, 0, 1920, 1080), (1920, 0, 2560, 1440)


def test_the_ball_is_on_the_main_screen_and_below_a_panel() -> None:
    whole = (0, 0, 4480, 1440)
    assert main_area([(False, LEFT), (True, RIGHT)], None, whole) == RIGHT
    assert main_area([], None, whole) == whole
    assert main_area([(True, LEFT)], (0, 32, 1920, 1048), whole) == (0, 32, 1920, 1048)
    # Space that is kept free at the bottom of a screen above is not a panel of this one.
    assert main_area([(True, LEFT)], (0, 700, 1920, 380), whole) == LEFT


def test_the_ball_is_cut_out_where_nothing_can_be_half_see_through() -> None:
    mask = Image.new("L", (20, 10))
    ImageDraw.Draw(mask).rectangle((5, 2, 9, 3), fill=255)
    assert rows_of(mask, 1) == [(5, 2, 5, 1), (5, 3, 5, 1)]
    assert rows_of(Image.new("L", (20, 10))) == []


def test_voices() -> None:
    lines = ["English (America)\ten-US\tnone", "Bengali\tbn\tnone", "odd", "Nothing\tnone\tx"]
    assert sd.languages_of(lines) == ["en-US", "bn"]
    assert sd.best("en-US", ["en-GB", "en-us"]) == "en-us"
    assert sd.best("en-US", ["en-GB", "en"]) == "en"
    assert sd.best("tlh", ["en-GB", "en"]) is None


def test_the_text_that_is_read_aloud_cannot_give_commands() -> None:
    sent = sd.harmless("Hello\n.\nQUIT\r\n..x\n\nend")
    assert sent == "Hello\r\n..\r\nQUIT\r\n...x\r\nend"
    assert "\r\n.\r\n" not in f"\r\n{sent}\r\n"


def _speech(*answers: bytes) -> tuple[sd.Speech, socket.socket]:
    ours, theirs = socket.socketpair()
    speech = sd.Speech.__new__(sd.Speech)
    speech._line, speech._socket = b"", ours
    theirs.sendall(b"".join(answers))
    return speech, theirs


def test_it_waits_until_it_is_said_and_stops_at_once() -> None:
    on, ready, taken = b"220 OK\r\n", b"230 OK\r\n", b"225-7\r\n225 OK\r\n"
    ended = threading.Event()
    speech, other = _speech(on, on, ready, taken, b"702-7\r\n702 END\r\n")
    speech.say("Hello", ended)
    assert b"SPEAK\r\nHello\r\n.\r\n" in other.recv(9999)
    speech.close()
    ended.set()
    speech, other = _speech(on, on, ready, taken)
    speech.say("Hello", ended)
    assert other.recv(9999).endswith(b"CANCEL SELF\r\n")
    speech.close()


@pytest.mark.skipif(sys.platform == "darwin", reason="test_mac.py has the one of the Mac")
def test_start_with_the_pc(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setattr(sign_in, "program", lambda: '/home/a b/$x/JARVIS "1" 100%')
    sign_in.set_on(True)
    entry = (tmp_path / "autostart" / "jarvis.desktop").read_text(encoding="utf-8")
    assert sign_in.is_on()
    assert 'Exec="/home/a b/\\\\$x/JARVIS \\\\"1\\\\" 100%%" --minimized\n' in entry
    sign_in.set_on(False)
    sign_in.set_on(False)
    assert not sign_in.is_on()


def test_the_words_name_the_right_system(monkeypatch: pytest.MonkeyPatch) -> None:
    text = "Windows has no voice for this language yet"
    monkeypatch.setattr(languages.sys, "platform", "win32")
    assert languages.tr(text) == text
    monkeypatch.setattr(languages.sys, "platform", "linux")
    assert languages.tr(text) == "Linux has no voice for this language yet"
    try:
        languages.use("es")
        assert "Linux" in languages.tr(text) and "Windows" not in languages.tr(text)
    finally:
        languages.use("")


def test_sound_settings_of_the_desktop(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("shutil.which", lambda name: f"/usr/bin/{name}")
    assert sound_settings({"XDG_CURRENT_DESKTOP": "ubuntu:GNOME"}) == [
        "/usr/bin/gnome-control-center",
        "sound",
    ]
    assert sound_settings({"XDG_CURRENT_DESKTOP": "XFCE"}) == ["/usr/bin/pavucontrol"]
    monkeypatch.setattr("shutil.which", lambda name: None)
    assert sound_settings({}) is None


def test_looking_for_keys_never_opens_a_question_without_need(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """keyring itself makes a store when there is none, and the desktop asks for a password."""
    import keyring

    from jarvis_desktop.security import secrets

    class Item:
        asked = 0

        def is_locked(self) -> bool:
            return True

        def unlock(self) -> bool:
            Item.asked += 1
            return True  # the person closed the question

        def get_secret(self) -> bytes:
            raise AssertionError("locked")

    items: list[Item] = []
    store = SimpleNamespace(
        dbus_init=lambda: SimpleNamespace(close=lambda: None),
        search_items=lambda line, wanted: iter(items),
    )
    backend = type("Keyring", (), {"__module__": "keyring.backends.SecretService"})()
    monkeypatch.setitem(sys.modules, "secretstorage", store)
    monkeypatch.setattr(keyring, "get_keyring", lambda: backend)
    monkeypatch.setattr(keyring, "get_password", lambda *a: pytest.fail("this asks"))
    monkeypatch.setattr(secrets.sys, "platform", "linux")
    monkeypatch.setattr(secrets, "_refused", False)
    for _, variable, _ in secrets.AI_SERVICES.values():
        monkeypatch.delenv(variable, raising=False)
    assert secrets.get_api_keys() == {}
    items.append(Item())
    assert secrets.get_api_keys() == {}
    assert Item.asked == 1  # once, not for each service
    monkeypatch.setattr(secrets, "_refused", False)
    monkeypatch.setattr(Item, "is_locked", lambda self: False)
    monkeypatch.setattr(Item, "get_secret", lambda self: b"a-key-that-is-not-real")
    assert secrets.get_api_key() == "a-key-that-is-not-real"
