"""The pure logic behind the JARVIS window (no display needed)."""

from __future__ import annotations

import pytest

gui = pytest.importorskip("jarvis_desktop.gui", exc_type=ImportError)


@pytest.mark.parametrize(
    ("phone", "ai_open", "shown"),
    [(False, False, "pair"), (True, False, "dash"), (False, True, "ai"), (True, True, "ai")],
)
def test_page(phone: bool, ai_open: bool, shown: str) -> None:
    """The AI key never stands between the installation and the QR code."""
    assert gui.page(phone, ai_open) == shown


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
    without = gui.status_view({"state": "ready", "planner": "not_configured"})[2]
    assert without == "Your phone can see and control this PC."


@pytest.mark.parametrize("ended", ["completed", "failed", "cancelled"])
def test_finished_task_does_not_show_as_working(ended: str) -> None:
    # The agent keeps the last task in its status after it ends.
    assert gui.status_view({"state": "ready", "active_task": {"state": ended}})[0] == "Ready"
    assert gui.status_view({"state": "ready", "active_task": {"state": "planning"}})[0] == "Working"


def test_countdown_text() -> None:
    assert gui.countdown_text(119.7) == "1:59"
    assert gui.countdown_text(5) == "0:05"
    assert gui.countdown_text(-3) == "0:00"
