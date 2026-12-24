"""Every page of the window can be built and laid out, with invented data.

The window is never shown: it stays withdrawn, and nothing outside it is touched.
"""

from __future__ import annotations

import time
import tkinter as tk
from collections.abc import Iterator
from pathlib import Path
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
    monkeypatch.setattr(Controller, "public_url", "https://pc.example.ts.net")
    link = "jarvis://pair?c=ABCD2345"
    monkeypatch.setattr(
        Controller,
        "start_pairing",
        lambda _s: Pairing("ABCD2345", time.monotonic() + 60, link, "https://pc.example/pair#c=A"),
    )
    for name in ("poll", "check_remote", "settle", "detect_tailscale"):
        monkeypatch.setattr(gui.JarvisWindow, name, lambda *_a, **_k: None)
    c = Controller(Settings(data_dir=tmp_path))
    c._client = _Agent()  # type: ignore[assignment]
    w = gui.JarvisWindow(root, c, None)
    w.devices_loaded, w.status_loaded, w.remote_ok = True, True, False
    w.status = {"state": "ready"}
    w.saved = saved  # type: ignore[attr-defined]
    yield w
    kit._pictures.clear()
    root.destroy()


def words(parent: tk.Misc) -> list[str]:
    """All text on a page, buttons included."""
    found: list[str] = []
    for w in parent.winfo_children():
        if "text" in (w.keys() or ()):
            found.append(str(w.cget("text")))
        found += words(w)
    return found


def test_setup_pages(window: gui.JarvisWindow) -> None:
    window.render(force=True)
    assert {"Google Gemini", "OpenRouter", "Set up"} <= set(words(window.body))
    window.choose_service("gemini")
    assert "Save key" in words(window.body)
    window.choose_service(gui.LOCAL)
    assert {"Search", "Use this model"} <= set(words(window.body))

    window._key_service = None
    window.saved.append("gemini")  # type: ignore[attr-defined]
    window.render(force=True)
    assert "Connect" in words(window.body)
    window.remote_ok = True
    window.render(force=True)
    assert "New code" in words(window.body)


def test_dashboard_keeps_every_control(window: gui.JarvisWindow) -> None:
    window.saved[:] = ["gemini"]  # type: ignore[attr-defined]
    window.remote_ok = True
    window.devices = [{"device_id": "a", "name": "Pixel"}]
    window.render(force=True)
    shown = set(words(window.body))
    assert {"STOP", "Add another device", "Pixel", "Remove"} <= shown
    assert {"AI keys", "Reconnect", "Quit", "https://pc.example.ts.net"} <= shown

    assert not window.resume_btn.winfo_manager()
    window.status = {"state": "stopped"}
    window.update_dynamic()
    assert window.resume_btn.winfo_manager()
