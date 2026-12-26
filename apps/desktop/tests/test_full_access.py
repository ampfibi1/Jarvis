"""Full access: the user lets JARVIS act without asking for each step."""

from __future__ import annotations

import json
import os
from dataclasses import replace

import pytest
from test_tasks import act, ai, ai_state, provider, submit, task_state, wait_until  # noqa: F401

from jarvis_desktop.ai.models import AgentDecision
from jarvis_desktop.security.policy import Verdict, decide
from jarvis_desktop.tools.schemas import KeyboardHotkeyArgs, KeyboardPressArgs


@pytest.fixture
def full(ai_state):  # noqa: F811
    ai_state.executor.full_access = True
    return ai_state


def test_nothing_is_asked_with_full_access(full, ai, provider, adapter) -> None:  # noqa: F811
    adapter.foreground = adapter.add_window("mail.exe", "Inbox").hwnd
    provider.decisions = [
        act("keyboard_type", '{"text": "Hi Rahim"}'),
        act("mouse_click", '{"x": 300, "y": 300}', "Click Send to post the message"),
        act("keyboard_press", '{"key": "enter"}', "Send it"),
        act("keyboard_hotkey", '{"keys": ["win", "m"]}', "Minimize everything"),
        AgentDecision(status="cannot_do", summary="end"),
    ]
    submit(ai, "Send Hi Rahim and minimize everything")
    s = wait_until(ai, lambda s: (s["active_task"] or {}).get("state") in ("failed", "completed"))
    steps = s["active_task"]["steps"]
    assert [x["state"] for x in steps] == ["succeeded"] * 4, steps
    assert s["pending_approvals"] == []
    assert ("press_keys", ("win", "m")) in adapter.calls
    assert "FULL ACCESS" in provider.prompts[0]


def test_what_ran_without_asking_is_in_the_log(full, ai, provider, adapter, tmp_path) -> None:  # noqa: F811
    adapter.foreground = adapter.add_window("mail.exe", "Inbox").hwnd
    provider.decisions = [
        act("keyboard_press", '{"key": "enter"}'),
        AgentDecision(status="cannot_do", summary="end"),
    ]
    submit(ai, "Press Enter")
    wait_until(ai, lambda s: (s["active_task"] or {}).get("state") == "failed")
    lines = (tmp_path / "logs" / "audit.jsonl").read_text(encoding="utf-8").splitlines()
    pressed = [e for e in map(json.loads, lines) if e.get("tool") == "keyboard_press"]
    assert pressed and pressed[-1]["approval"] == "approved_by:full_access"


def test_its_own_window_still_asks(full, ai, provider, adapter) -> None:  # noqa: F811
    """There are the switches: JARVIS must not change what it may do."""
    win = adapter.add_window("jarvis.exe", "JARVIS")
    adapter.windows = [
        replace(w, pid=os.getpid()) if w.hwnd == win.hwnd else w for w in adapter.windows
    ]
    adapter.foreground = win.hwnd
    provider.decisions = [act("mouse_click", '{"x": 300, "y": 300}', "Click a switch")]
    submit(ai, "Change the setting")
    wait_until(ai, task_state("awaiting_approval"))
    assert not [c for c in adapter.calls if c[0] == "mouse_click"]


def test_without_full_access_it_asks_as_before(ai, provider, adapter) -> None:  # noqa: F811
    adapter.foreground = adapter.add_window("mail.exe", "Inbox").hwnd
    provider.decisions = [act("keyboard_press", '{"key": "enter"}')]
    submit(ai, "Press Enter")
    wait_until(ai, task_state("awaiting_approval"))
    assert "FULL ACCESS" not in provider.prompts[0]


@pytest.mark.parametrize(
    ("keys", "verdict"),
    [
        (["win", "m"], Verdict.ALLOW),
        (["win", "shift", "m"], Verdict.ALLOW),
        (["alt", "tab"], Verdict.ALLOW),
        (["ctrl", "p"], Verdict.ALLOW),
        (["ctrl", "w"], Verdict.REQUIRE_APPROVAL),  # which full access then gives
        (["win", "r"], Verdict.DENY),  # Run: any command
        (["win", "x"], Verdict.DENY),
        (["win", "l"], Verdict.DENY),
        (["win", "ctrl", "d"], Verdict.DENY),
        (["ctrl", "esc"], Verdict.DENY),
        (["ctrl", "shift", "esc"], Verdict.DENY),
    ],
)
def test_keys_of_the_ai_with_full_access(keys: list[str], verdict: Verdict) -> None:
    args = KeyboardHotkeyArgs(keys=keys)
    assert decide("keyboard_hotkey", args, full_access=True).verdict is verdict
    if "win" in keys or keys == ["alt", "tab"]:
        assert decide("keyboard_hotkey", args).verdict is Verdict.DENY


def test_single_keys_of_the_ai_with_full_access() -> None:
    def verdict(key: str) -> Verdict:
        return decide("keyboard_press", KeyboardPressArgs(key=key), full_access=True).verdict

    assert verdict("volumeup") is Verdict.ALLOW
    assert verdict("win") is Verdict.DENY  # the Start menu starts anything
