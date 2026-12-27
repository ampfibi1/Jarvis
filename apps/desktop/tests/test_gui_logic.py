"""The pure logic behind the JARVIS window (no display needed)."""

from __future__ import annotations

import signal
import sys
from datetime import datetime
from types import SimpleNamespace
from typing import Any

import pytest

gui = pytest.importorskip("jarvis_desktop.gui", exc_type=ImportError)


@pytest.mark.parametrize(
    ("phone", "tab", "shown"),
    [
        (False, "home", "pair"),
        (False, "devices", "pair"),
        (False, "settings", "pair"),
        (False, "ai", "ai"),
        (True, "home", "home"),
        (True, "devices", "devices"),
        (True, "ai", "ai"),
        (True, "settings", "settings"),
    ],
)
def test_page(phone: bool, tab: str, shown: str) -> None:
    """The AI key never stands between the installation and the QR code."""
    assert gui.page(phone, tab) == shown


@pytest.mark.parametrize(
    ("screen", "size"),
    [
        ((1920, 1080, 1.0), (1080, 680)),
        ((1366, 768, 1.0), (1080, 624)),
        ((1920, 1080, 1.5), (1620, 864)),
        ((1280, 720, 1.25), (1180, 540)),
    ],
)
def test_the_window_is_wide_on_every_screen(
    screen: tuple[int, int, float], size: tuple[int, int]
) -> None:
    width, height = gui.window_size(*screen)
    assert (width, height) == size
    assert width > height * 1.4


def test_when_text() -> None:
    now = datetime(2026, 12, 25, 15, 0)
    assert gui.when_text("2026-12-25T14:05:00", now) == "14:05"
    assert gui.when_text("2026-12-24T23:59:00", now) == "Yesterday"
    assert gui.when_text("2026-12-09T10:00:00", now) == "9 Dec"
    assert gui.when_text("not a date", now) == ""


@pytest.mark.parametrize(
    ("state", "words"),
    [
        ("completed", "Done"),
        ("failed", "Not finished"),
        ("cancelled", "Cancelled"),
        ("awaiting_approval", "Waiting for you"),
        ("needs_user_input", "Waiting for you"),
        ("paused", "Paused"),
        ("executing", "Working"),
    ],
)
def test_how_a_task_went(state: str, words: str) -> None:
    assert gui.task_view(state)[0] == words


def test_connection_text() -> None:
    assert "anywhere" in gui.connection_text(True, True, False)
    assert "same Wi-Fi" in gui.connection_text(False, False, True)
    assert "Reconnecting" in gui.connection_text(True, False, True)
    assert "Waiting" in gui.connection_text(True, False, False)
    assert gui.connection_text(False, False, False) == "Not connected"


def test_status_view() -> None:
    assert gui.status_view(None)[0] == "Offline"
    assert gui.status_view({"state": "stopped"})[0] == "Stopped"
    assert gui.status_view({"state": "running", "active_task": {"id": "t"}})[0] == "Working"
    assert gui.status_view({"state": "running", "active_task": None})[0] == "Ready"


def test_without_ai_the_window_promises_only_what_works() -> None:
    assert "instructions" in gui.status_view({"state": "ready", "planner": "configured"})[2]
    alone = gui.status_view({"state": "ready", "planner": "configured"}, phone=False, talk=True)
    assert alone[2] == "Press Talk and say what to do."
    asks = {"state": "awaiting_approval", "origin_device": "this PC"}
    assert "top of the screen" in gui.status_view({"state": "ready", "active_task": asks})[2]
    without = gui.status_view({"state": "ready", "planner": "not_configured"})[2]
    here = "Mac" if sys.platform == "darwin" else "PC"
    assert without == f"Your phone can see and control this {here}."


def test_a_paused_task_does_not_show_as_working() -> None:
    def view(state: str, device: str) -> tuple[str, str, str]:
        task = {"state": state, "origin_device": device}
        return gui.status_view({"state": "ready", "active_task": task})

    assert view("paused", "this PC")[0] == "Paused"
    assert "top of the screen" in view("paused", "this PC")[2]
    assert "phone" in view("connection_lost", "Pixel")[2]


@pytest.mark.parametrize("ended", ["completed", "failed", "cancelled"])
def test_finished_task_does_not_show_as_working(ended: str) -> None:
    # The agent keeps the last task in its status after it ends.
    assert gui.status_view({"state": "ready", "active_task": {"state": ended}})[0] == "Ready"
    assert gui.status_view({"state": "ready", "active_task": {"state": "planning"}})[0] == "Working"


def test_countdown_text() -> None:
    assert gui.countdown_text(119.7) == "1:59"
    assert gui.countdown_text(5) == "0:05"
    assert gui.countdown_text(-3) == "0:00"


@pytest.mark.skipif(sys.platform == "win32", reason="Windows ends programs in another way")
def test_signing_out_closes_it_like_a_person_does() -> None:
    before = {kind: signal.getsignal(kind) for kind in (signal.SIGTERM, signal.SIGHUP)}
    asked: list[str] = []
    root = SimpleNamespace(after=lambda _ms, do: do())
    window: Any = SimpleNamespace(root=root, shut_down=lambda: asked.append("closed"))
    try:
        gui.end_when_told(window)
        signal.raise_signal(signal.SIGTERM)
        assert asked == ["closed"]
        assert signal.getsignal(signal.SIGTERM) == signal.SIG_DFL  # the next one ends it at once
    finally:
        for kind, what in before.items():
            signal.signal(kind, what)
