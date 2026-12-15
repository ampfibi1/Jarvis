"""The pure logic behind the JARVIS window (no display needed)."""

from __future__ import annotations

import pytest

gui = pytest.importorskip("jarvis_desktop.gui", exc_type=ImportError)


@pytest.mark.parametrize(
    ("key", "conn", "phone", "step"),
    [
        (False, False, False, 0),
        (False, True, True, 0),
        (True, False, False, 1),
        (True, False, True, 1),
        (True, True, False, 2),
        (True, True, True, 3),
    ],
)
def test_current_step(key: bool, conn: bool, phone: bool, step: int) -> None:
    assert gui.current_step(key, conn, phone) == step
    assert gui.next_step(key, conn, phone)


def test_status_view() -> None:
    assert gui.status_view(None)[0] == "Offline"
    assert gui.status_view({"state": "stopped"})[0] == "Stopped"
    assert gui.status_view({"state": "running", "active_task": {"id": "t"}})[0] == "Working"
    assert gui.status_view({"state": "running", "active_task": None})[0] == "Ready"


def test_countdown_text() -> None:
    assert gui.countdown_text(119.7) == "1:59"
    assert gui.countdown_text(5) == "0:05"
    assert gui.countdown_text(-3) == "0:00"
