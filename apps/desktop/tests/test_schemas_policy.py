"""Unit: tool argument validation and the policy table."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from jarvis_desktop.security.policy import Verdict, decide
from jarvis_desktop.tools.schemas import (
    AppArgs,
    KeyboardHotkeyArgs,
    KeyboardPressArgs,
    KeyboardTypeArgs,
    MouseClickArgs,
    MouseScrollArgs,
    NoArgs,
)


@pytest.mark.parametrize(
    "text",
    [
        "Hello world",
        "আমি বাংলা লিখছি",  # Bangla
        "ami bhalo achi, kemon acho?",  # Banglish
        "ক্ষ্ম জ্ঞ র‍্যাব",  # conjuncts incl. ZWJ
        "emoji 😀 ok",
        "tab\tseparated",
    ],
)
def test_type_accepts_unicode(text: str) -> None:
    assert KeyboardTypeArgs.model_validate({"text": text}).text == text


@pytest.mark.parametrize("text", ["line1\nline2", "cr\r", "nul\x00", "esc\x1b[", "ls\u2028x", ""])
def test_type_rejects_control_and_empty(text: str) -> None:
    with pytest.raises(ValidationError):
        KeyboardTypeArgs.model_validate({"text": text})


def test_type_length_limit() -> None:
    KeyboardTypeArgs.model_validate({"text": "a" * 500})
    with pytest.raises(ValidationError):
        KeyboardTypeArgs.model_validate({"text": "a" * 501})


def test_extra_fields_and_coercion_rejected() -> None:
    with pytest.raises(ValidationError):
        MouseClickArgs.model_validate({"x": 1, "y": 2, "shell": "cmd"})
    with pytest.raises(ValidationError):
        MouseClickArgs.model_validate({"x": "1", "y": 2})  # strict: no str->int
    with pytest.raises(ValidationError):
        MouseClickArgs.model_validate({"x": 1.5, "y": 2})
    with pytest.raises(ValidationError):
        NoArgs.model_validate({"anything": 1})


def test_click_and_scroll_limits() -> None:
    with pytest.raises(ValidationError):
        MouseClickArgs.model_validate({"x": 1, "y": 1, "count": 3})
    with pytest.raises(ValidationError):
        MouseClickArgs.model_validate({"x": 1, "y": 1, "button": "x1"})
    with pytest.raises(ValidationError):
        MouseScrollArgs.model_validate({"x": 1, "y": 1, "notches": 21})
    with pytest.raises(ValidationError):
        MouseScrollArgs.model_validate({"x": 1, "y": 1, "notches": 0})


@pytest.mark.parametrize("app", ["Notepad", "../notepad", "c:\\x.exe", "a b", ""])
def test_app_id_format(app: str) -> None:
    with pytest.raises(ValidationError):
        AppArgs.model_validate({"app": app})


def test_expected_process_format() -> None:
    MouseClickArgs.model_validate({"x": 1, "y": 1, "expected_process": "notepad.exe"})
    with pytest.raises(ValidationError):
        MouseClickArgs.model_validate({"x": 1, "y": 1, "expected_process": "..\\evil"})


def test_key_normalization_and_rejections() -> None:
    assert KeyboardPressArgs.model_validate({"key": "Escape"}).key == "esc"
    for bad in ["lwin", "ctrl", "capslock", "f13"]:
        with pytest.raises(ValidationError):
            KeyboardPressArgs.model_validate({"key": bad})


def test_hotkey_shape() -> None:
    assert KeyboardHotkeyArgs.model_validate({"keys": ["Shift", "Ctrl", "Tab"]}).keys == [
        "ctrl",
        "shift",
        "tab",
    ]
    for bad in (["ctrl"], ["a", "ctrl"], ["ctrl", "ctrl"], ["r", "win"], ["ctrl", "a", "b"]):
        with pytest.raises(ValidationError):
            KeyboardHotkeyArgs.model_validate({"keys": bad})


def _hk(*keys: str) -> KeyboardHotkeyArgs:
    return KeyboardHotkeyArgs.model_validate({"keys": list(keys)})


@pytest.mark.parametrize(
    ("tool", "args", "verdict"),
    [
        ("capture_screenshot", NoArgs(), Verdict.ALLOW),
        ("keyboard_type", KeyboardTypeArgs(text="hi"), Verdict.ALLOW),
        ("keyboard_press", KeyboardPressArgs(key="tab"), Verdict.ALLOW),
        ("keyboard_press", KeyboardPressArgs(key="enter"), Verdict.REQUIRE_APPROVAL),
        ("keyboard_hotkey", _hk("ctrl", "c"), Verdict.ALLOW),
        ("keyboard_hotkey", _hk("ctrl", "enter"), Verdict.REQUIRE_APPROVAL),
        ("keyboard_hotkey", _hk("alt", "f4"), Verdict.REQUIRE_APPROVAL),
        ("keyboard_hotkey", _hk("ctrl", "s"), Verdict.REQUIRE_APPROVAL),
        ("keyboard_hotkey", _hk("ctrl", "w"), Verdict.REQUIRE_APPROVAL),
        ("keyboard_hotkey", _hk("ctrl", "shift", "esc"), Verdict.DENY),  # task manager
        ("keyboard_hotkey", _hk("alt", "tab"), Verdict.DENY),
        ("keyboard_hotkey", _hk("ctrl", "alt", "delete"), Verdict.DENY),
        ("keyboard_hotkey", _hk("win", "r"), Verdict.DENY),
        ("keyboard_hotkey", _hk("win", "m"), Verdict.DENY),
        ("keyboard_press", KeyboardPressArgs(key="win"), Verdict.DENY),
        ("keyboard_press", KeyboardPressArgs(key="printscreen"), Verdict.DENY),
        ("keyboard_press", KeyboardPressArgs(key="volumeup"), Verdict.DENY),
        ("run_shell", NoArgs(), Verdict.DENY),
    ],
)
def test_policy_table(tool: str, args, verdict: Verdict) -> None:
    assert decide(tool, args).verdict is verdict


def test_a_person_in_control_may_press_any_key() -> None:
    for keys in (
        ["win", "m"],
        ["win", "r"],
        ["alt", "tab"],
        ["ctrl", "shift", "esc"],
        ["alt", "f4"],
    ):
        assert decide("keyboard_hotkey", _hk(*keys), by_hand=True).verdict is Verdict.ALLOW
    for key in ("win", "printscreen", "volumeup", "f11"):
        args = KeyboardPressArgs(key=key)
        assert decide("keyboard_press", args, by_hand=True).verdict is Verdict.ALLOW
    # Nobody could unlock the PC from the phone.
    assert decide("keyboard_hotkey", _hk("win", "l"), by_hand=True).verdict is Verdict.DENY


def test_policy_fails_closed_on_error() -> None:
    # KeyboardHotkeyArgs subclass whose attribute access explodes
    class BadHotkey(KeyboardHotkeyArgs):
        def __getattribute__(self, name: str):
            if name == "keys":
                raise RuntimeError("boom")
            return super().__getattribute__(name)

    bad = BadHotkey.model_construct(keys=["ctrl", "c"])
    assert decide("keyboard_hotkey", bad).verdict is Verdict.DENY


@pytest.mark.parametrize(
    "url",
    [
        "https://www.google.com/search?q=NestJS+authentication",
        "https://chatgpt.com/",
        "https://bn.wikipedia.org/wiki/%E0%A6%AC%E0%A6%BE%E0%A6%82%E0%A6%B2%E0%A6%BE",
    ],
)
def test_open_url_accepts_https(url: str) -> None:
    from jarvis_desktop.tools.schemas import OpenUrlArgs

    assert OpenUrlArgs.model_validate({"app": "chrome", "url": url}).url == url


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com",
        "file:///C:/Windows/System32/cmd.exe",
        "javascript:alert(1)",
        "https://example.com --disable-web-security",
        "--app=https://x.com",
        "https://user:pass@example.com",
        "https://google.com@evil.com",
        "https:///nohost",
        "data:text/html,hi",
        "https://x.com/\n--flag",
    ],
)
def test_open_url_rejects_unsafe(url: str) -> None:
    from jarvis_desktop.tools.schemas import OpenUrlArgs

    with pytest.raises(ValidationError):
        OpenUrlArgs.model_validate({"app": "chrome", "url": url})
