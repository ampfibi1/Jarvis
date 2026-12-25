"""Every page of the window can be built and laid out, with invented data.

The window is never shown: it stays withdrawn, and nothing outside it is touched.
"""

from __future__ import annotations

import time
import tkinter as tk
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from jarvis_desktop import gui
from jarvis_desktop import window_kit as kit
from jarvis_desktop.config import Settings
from jarvis_desktop.controller import Controller, Pairing


class _Agent:
    """Answers every call the window makes to the agent."""

    def __getattr__(self, _name: str) -> Any:
        return lambda *_a, **_k: (200, {"devices": []})


@pytest.fixture(scope="module")
def window(tmp_path_factory: pytest.TempPathFactory) -> Iterator[gui.JarvisWindow]:
    """One for all tests: Tk does not start twice reliably in one program."""
    with pytest.MonkeyPatch.context() as monkeypatch:
        yield from _window(tmp_path_factory.mktemp("window"), monkeypatch)


def _window(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[gui.JarvisWindow]:
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("no screen here")
    root.withdraw()
    saved: list[str] = []
    monkeypatch.setattr(Controller, "saved_services", lambda _s: saved)
    monkeypatch.setattr(Controller, "has_ai", lambda _s: bool(saved))
    monkeypatch.setattr(Controller, "find_local_ai", lambda _s: [])
    monkeypatch.setattr(
        Controller,
        "start_pairing",
        lambda _s: Pairing(
            "ABCD2345", time.monotonic() + 60, "https://relay.example/pair#c=A", True
        ),
    )
    for name in ("poll", "settle"):
        monkeypatch.setattr(gui.JarvisWindow, name, lambda *_a, **_k: None)
    c = Controller(Settings(data_dir=tmp_path, relay="https://relay.example"))
    c._client = _Agent()  # type: ignore[assignment]
    w = gui.JarvisWindow(root, c, None)
    w.devices_loaded, w.status_loaded = True, True
    w.status = {"state": "ready"}
    w.saved = saved  # type: ignore[attr-defined]
    yield w
    kit._pictures.clear()
    root.destroy()


@pytest.fixture(autouse=True)
def fresh(window: gui.JarvisWindow) -> None:
    window.saved.clear()  # type: ignore[attr-defined]
    window.devices, window.status = [], {"state": "ready"}
    window._ai_open, window._key_service, window._known_devices = False, None, None


def words(parent: tk.Misc) -> list[str]:
    """All text on a page, buttons included."""
    found: list[str] = []
    for w in parent.winfo_children():
        if "text" in (w.keys() or ()):
            found.append(str(w.cget("text")))
        found += words(w)
    return found


def test_the_window_starts_with_the_code_and_nothing_else(window: gui.JarvisWindow) -> None:
    window.render(force=True)
    shown = set(words(window.body))
    assert {"Scan this with your phone's camera", "New code"} <= shown
    assert not shown & {"Google Gemini", "AI key", "Phone", "Talking and AI"}


def test_ai_is_turned_on_from_the_dashboard(window: gui.JarvisWindow) -> None:
    window.devices = [{"device_id": "a", "name": "Pixel"}]
    window.render(force=True)
    assert {"Talking and AI", "Off", "Turn on"} <= set(words(window.body))

    window.open_ai()
    assert {"Google Gemini", "OpenRouter", "Set up", "Back"} <= set(words(window.body))
    window.choose_service("gemini")
    assert "Save key" in words(window.body)
    window.choose_service(gui.LOCAL)
    assert {"Search", "Use this model"} <= set(words(window.body))

    window.close_ai()
    assert "STOP" in words(window.body)
    window.saved.append("gemini")  # type: ignore[attr-defined]
    window.render(force=True)
    assert {"Google Gemini", "Change"} <= set(words(window.body))


def test_the_ai_page_goes_back_to_the_code_without_a_phone(window: gui.JarvisWindow) -> None:
    window.open_ai("gemini")
    assert "Save key" in words(window.body)
    window.close_ai()
    assert "New code" in words(window.body)


def test_a_phone_opens_the_ai_page_although_the_window_is_hidden(
    window: gui.JarvisWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    window.devices = [{"device_id": "a", "name": "Pixel"}]
    window.render(force=True)
    shown: list[bool] = []
    monkeypatch.setattr(window, "show", lambda: shown.append(True))
    window._answer_ai_request()
    assert shown == [] and "STOP" in words(window.body)
    window.ai_wanted.set()  # from the agent's thread
    window._answer_ai_request()
    assert shown == [True] and "Google Gemini" in words(window.body)
    # Somebody who is in the middle of it is not sent back to the start.
    window.choose_service("gemini")
    window.ai_wanted.set()
    window._answer_ai_request()
    assert "Save key" in words(window.body)


def test_only_another_device_is_announced(
    window: gui.JarvisWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[str] = []
    monkeypatch.setattr(kit, "ask", lambda _r, title, *_a, **_k: asked.append(title))
    first, second = {"device_id": "a", "name": "Pixel"}, {"device_id": "b", "name": "Tablet"}
    window._known_devices = set()
    window.on_devices([first])  # the setup: the live screen on the phone says it all
    assert asked == []
    window._known_devices = {"a"}
    window.on_devices([first, second])
    assert asked == ["Device paired"]


def test_dashboard_keeps_every_control(window: gui.JarvisWindow) -> None:
    window.saved[:] = ["gemini"]  # type: ignore[attr-defined]
    window.devices = [{"device_id": "a", "name": "Pixel"}]
    window.render(force=True)
    shown = set(words(window.body))
    assert {"STOP", "Add another device", "Pixel", "Remove"} <= shown
    assert {"Change", "Connection", "Quit"} <= shown

    assert not window.resume_btn.winfo_manager()
    window.status = {"state": "stopped"}
    window.update_dynamic()
    assert window.resume_btn.winfo_manager()


def test_the_switch_to_be_asked_before_every_click(window: gui.JarvisWindow) -> None:
    """It is saved, and it counts at once, also in a running task."""
    tasks = SimpleNamespace(click_approval="app")
    window.c.runtime = SimpleNamespace(link=None, state=SimpleNamespace(tasks=tasks))  # type: ignore[assignment]
    window.devices = [{"device_id": "a", "name": "Pixel 9"}]
    try:
        window.render(force=True)
        assert "Ask before every click" in words(window.body)
        assert window.ask_each.get() is False
        window.ask_each.set(True)
        window.toggle_ask_each()
        assert tasks.click_approval == "always"
        saved = (window.c.settings.data_dir / "settings.env").read_text(encoding="utf-8")
        assert "JARVIS_AI_CLICK_APPROVAL=always" in saved
        window.render(force=True)
        assert window.ask_each.get() is True
        window.ask_each.set(False)
        window.toggle_ask_each()
        assert tasks.click_approval == window.c.settings.ai_click_approval == "app"
    finally:
        window.c.runtime = None
