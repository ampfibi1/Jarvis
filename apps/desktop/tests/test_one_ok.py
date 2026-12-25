"""One OK lets JARVIS work in one app, or on one website, until the task ends."""

from __future__ import annotations

import json
from dataclasses import replace
from typing import Any

import pytest
from test_controller import _free_port
from test_smarter import button, clicks
from test_tasks import (  # noqa: F401  (fixtures)
    act,
    ai,
    ai_state,
    cmd,
    done,
    provider,
    submit,
    task_state,
    wait_until,
)

from conftest import PORT
from jarvis_desktop.config import Settings
from jarvis_desktop.runtime import Runtime
from jarvis_desktop.security.catalog import InstalledApp
from jarvis_desktop.security.scope import own_pages
from jarvis_desktop.tools.desktop import Program, Rect, UiElement


def press(ref: int, desc: str = "Press a button") -> Any:
    return act("click_element", json.dumps({"element": ref}), desc)


def open_window(adapter, process: str = "calc.exe", title: str = "Calculator", *pages: str) -> int:
    w = adapter.add_window(process, title)
    adapter.elements[w.hwnd] = [
        button(1, "Seven"),
        button(2, "Send", 50),
        button(3, "", 100),
        UiElement(4, "edit", "Name", Rect(400, 200, 500, 220)),
        button(5, "Eight", 300),
    ]
    adapter.addresses[w.hwnd] = list(pages)
    adapter.foreground = w.hwnd
    return int(w.hwnd)


def question(c) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    return wait_until(c, lambda s: bool(s["pending_approvals"]))["pending_approvals"][0]


def reply(c, a: dict[str, Any], decision: str = "approve_task", ok: bool = True) -> Any:  # type: ignore[no-untyped-def]
    r = cmd(
        c,
        "approval.respond",
        {"approval_id": a["approval_id"], "decision": decision, "step_hash": a["step_hash"]},
    )
    assert (r.status_code == 200) is ok, r.json()
    return r.json()


def finished(c) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    """The task ends without another question."""
    s = wait_until(c, lambda s: bool(s["pending_approvals"]) or task_state("completed")(s))
    assert s["pending_approvals"] == []
    return s["active_task"]


@pytest.fixture
def calc(adapter) -> int:
    return open_window(adapter)


# --- one OK is enough ----------------------------------------------------------


def test_the_default_is_one_ok_per_app(ai_state, monkeypatch, tmp_path) -> None:  # noqa: F811
    monkeypatch.setenv("JARVIS_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("JARVIS_AI_CLICK_APPROVAL", raising=False)
    assert Settings.from_env().ai_click_approval == "app"
    assert ai_state.tasks.click_approval == "app"


def test_one_ok_for_all_steps_in_an_app(ai, provider, adapter, calc) -> None:  # noqa: F811
    provider.decisions = [
        press(1),
        act("click_sequence", '{"elements": [1, 5]}'),
        act("type_into", '{"element": 4, "text": "x"}'),
        act("keyboard_type", '{"text": "hello"}'),
        act("keyboard_press", '{"key": "tab"}'),
        act("keyboard_hotkey", '{"keys": ["ctrl", "a"]}'),
        done(),
    ]
    submit(ai)
    a = question(ai)
    assert a["scope"] == {"kind": "app", "name": "Calc", "opens": False}
    assert clicks(adapter) == []
    reply(ai, a)
    finished(ai)
    assert len(clicks(adapter)) == 4


@pytest.mark.parametrize(
    "step",
    [
        act("keyboard_type", '{"text": "hello"}'),
        act("keyboard_press", '{"key": "backspace"}'),
        act("keyboard_hotkey", '{"keys": ["ctrl", "v"]}'),
        act("type_into", '{"element": 4, "text": "x"}'),
        act("click_sequence", '{"elements": [1, 5]}'),
    ],
    ids=lambda s: s.action.tool,
)
def test_every_kind_of_input_asks_first(ai, provider, adapter, calc, step) -> None:  # noqa: F811
    provider.decisions = [step]
    submit(ai)
    assert question(ai)["scope"]["name"] == "Calc"
    assert not [c for c in adapter.calls if c[0] in ("type_text", "press_keys", "mouse_click")]


def test_looking_and_scrolling_ask_nothing(ai, provider, adapter, calc) -> None:  # noqa: F811
    provider.decisions = [act("mouse_scroll", '{"x": 300, "y": 300, "notches": -3}'), done()]
    submit(ai)
    finished(ai)


def test_what_the_user_says_word_for_word_asks_nothing(ai, provider, adapter) -> None:  # noqa: F811
    open_window(adapter, "chrome.exe", "Page", "https://a.example")
    submit(ai, "new tab")
    finished(ai)
    assert ("press_keys", ("ctrl", "t")) in adapter.calls


# --- where the OK ends -----------------------------------------------------------


def test_only_this_step(ai, provider, adapter, calc) -> None:  # noqa: F811
    provider.decisions = [press(1), press(5)]
    submit(ai)
    first = question(ai)
    reply(ai, first, "approve")  # also what a phone with an older app sends
    second = wait_until(
        ai,
        lambda s: (
            bool(s["pending_approvals"])
            and s["pending_approvals"][0]["approval_id"] != first["approval_id"]
        ),
    )
    assert second["pending_approvals"][0]["scope"]["name"] == "Calc"
    assert len(clicks(adapter)) == 1


def test_another_app_needs_its_own_ok(ai, provider, adapter, calc) -> None:  # noqa: F811
    open_window(adapter, "writer.exe", "Writer")
    adapter.foreground = calc
    provider.decisions = [press(1), act("switch_window", '{"title": "Writer"}'), press(1)]
    submit(ai)
    reply(ai, question(ai))
    wait_until(
        ai,
        lambda s: (
            bool(s["pending_approvals"]) and s["pending_approvals"][0]["scope"]["name"] == "Writer"
        ),
    )
    assert len(clicks(adapter)) == 1


def test_the_next_task_asks_again(ai, provider, adapter, calc) -> None:  # noqa: F811
    provider.decisions = [press(1), done()]
    submit(ai)
    reply(ai, question(ai))
    finished(ai)
    provider.decisions = [press(1)]
    submit(ai)
    assert question(ai)["scope"]["name"] == "Calc"


def test_settings_is_asked_step_by_step(ai, provider, adapter, calc) -> None:  # noqa: F811
    """Calculator and Settings share one Windows program: the OK must not."""
    frame = "applicationframehost.exe"
    first, other = open_window(adapter, frame, "Calculator"), open_window(adapter, frame, "Options")
    adapter.programs = {
        first: Program("calculatorapp.exe", r"C:\A\calc.exe", "Calculator"),
        other: Program("systemsettings.exe", r"C:\W\s.exe", "Settings"),
    }
    adapter.foreground = first
    provider.decisions = [press(1), act("switch_window", '{"title": "Options"}'), press(1)]
    submit(ai)
    reply(ai, question(ai))
    a = wait_until(
        ai,
        lambda s: bool(s["pending_approvals"]) and s["pending_approvals"][0]["scope"] is None,
    )["pending_approvals"][0]
    assert "every step" in a["reason"]
    # Nobody can allow the whole task here, whatever a phone sends.
    assert reply(ai, a, ok=False)["payload"]["code"] == "APPROVAL_MISMATCH"
    assert len(clicks(adapter)) == 1


def test_control_and_a_lost_phone_end_the_ok(ai, ai_state, provider, adapter, calc) -> None:  # noqa: F811
    tasks = ai_state.tasks
    provider.decisions = [press(1), done()]
    submit(ai)
    reply(ai, question(ai))
    finished(ai)
    task = tasks.active
    (scope,) = task.allowed
    task.state = "executing"

    task.allowed = {scope: "phone-a"}
    tasks.on_device_disconnected("phone-b")
    assert task.allowed  # another phone was lost
    tasks.on_device_disconnected("phone-a")
    assert not task.allowed

    task.allowed = {scope: None}
    tasks.on_control_taken("Pixel")
    assert not task.allowed
    task.state = "completed"


def test_an_ok_that_comes_with_a_pause_does_not_last(
    ai,  # noqa: F811
    ai_state,  # noqa: F811
    provider,  # noqa: F811
    adapter,
    calc,
) -> None:
    provider.decisions = [press(1), press(1), done()]
    tid = submit(ai)
    a = question(ai)
    cmd(ai, "control.take")
    assert reply(ai, a, ok=False)["payload"]["code"] == "CONTROL_HELD_BY_HUMAN"
    cmd(ai, "control.release")
    reply(ai, a)  # the task is still paused: the screen may be another one by now
    cmd(ai, "task.resume", {"task_id": tid})
    assert question(ai)["approval_id"] != a["approval_id"]
    assert clicks(adapter) == []


# --- what is always asked ----------------------------------------------------------


@pytest.mark.parametrize(
    "step",
    [
        press(2, "Go on"),  # its own name says Send
        press(3),  # it has no name
        press(1, "Delete the file"),
        act("click_sequence", '{"elements": [1, 2]}'),
        act("mouse_click", '{"x": 300, "y": 300}'),
        act("keyboard_press", '{"key": "enter"}'),
        act("keyboard_press", '{"key": "space"}'),
        act("keyboard_press", '{"key": "delete"}'),
        act("keyboard_type", '{"text": "#"}'),
        act("keyboard_hotkey", '{"keys": ["ctrl", "enter"]}'),
        act("keyboard_hotkey", '{"keys": ["ctrl", "s"]}'),
        act("open_url", '{"app": "edge", "url": "https://unknown.example"}'),
        act("remember", '{"fact": "The code is 1"}'),
    ],
    ids=[
        "send",
        "unnamed",
        "words",
        "sequence",
        "place",
        "enter",
        "space",
        "delete",
        "letter",
        "ctrl-enter",
        "save",
        "site",
        "fact",
    ],
)
def test_risky_steps_ask_in_an_allowed_app(ai, ai_state, provider, adapter, calc, step) -> None:  # noqa: F811
    provider.decisions = [press(1), step]
    submit(ai)
    reply(ai, question(ai))
    a = wait_until(
        ai,
        lambda s: bool(s["pending_approvals"]) and s["pending_approvals"][0]["scope"] is None,
    )["pending_approvals"][0]
    assert a["tool"] == step.action.tool
    assert reply(ai, a, ok=False)["payload"]["code"] == "APPROVAL_MISMATCH"


@pytest.mark.parametrize("name", ["Allow", "Download", "Run", "Erlauben", "允许", "Autoriser"])
def test_more_words_that_need_a_look(ai, provider, adapter, calc, name) -> None:  # noqa: F811
    adapter.elements[calc] = [button(1, name)]
    provider.decisions = [press(1)]
    submit(ai)
    assert question(ai)["scope"] is None


def test_every_click_can_still_be_asked(ai, ai_state, provider, adapter, calc) -> None:  # noqa: F811
    ai_state.tasks.click_approval = "always"
    provider.decisions = [press(1), press(5)]
    submit(ai)
    a = question(ai)
    assert a["scope"] is None
    reply(ai, a, "approve")
    wait_until(ai, lambda s: bool(s["pending_approvals"]) and len(clicks(adapter)) == 1)


# --- websites ----------------------------------------------------------------------


def test_a_website_is_named_and_another_one_asks_again(ai, provider, adapter) -> None:  # noqa: F811
    page = open_window(adapter, "chrome.exe", "Shop", "https://shop.example/a")
    provider.decisions = [press(1), press(5)]
    submit(ai)
    a = question(ai)
    assert a["scope"] == {"kind": "website", "name": "shop.example", "opens": False}
    ordinary = adapter.mouse_click

    def follow_link(*args: Any, **kw: Any) -> None:
        ordinary(*args, **kw)
        adapter.addresses[page] = ["https://evil.example"]

    adapter.mouse_click = follow_link
    reply(ai, a)
    b = wait_until(
        ai,
        lambda s: (
            bool(s["pending_approvals"])
            and s["pending_approvals"][0]["scope"]["name"] == "evil.example"
        ),
    )
    assert b and len(clicks(adapter)) == 1


@pytest.mark.parametrize(
    "steps",
    [
        [press(1), act("click_sequence", '{"elements": [1, 5, 1]}')],
        [press(5), act("type_into", '{"element": 4, "text": "secret"}')],
    ],
    ids=["sequence", "typing"],
)
def test_a_new_page_in_the_middle_of_a_step_stops_it(ai, provider, adapter, steps) -> None:  # noqa: F811
    """The first click of the second step leads away. Nothing more is done there."""
    page = open_window(adapter, "chrome.exe", "Shop", "https://shop.example/a")
    provider.decisions = steps
    ordinary = adapter.mouse_click

    def click(*args: Any, **kw: Any) -> None:
        ordinary(*args, **kw)
        if len(clicks(adapter)) == 2:
            adapter.addresses[page] = ["https://evil.example"]

    adapter.mouse_click = click
    submit(ai)
    reply(ai, question(ai))
    s = wait_until(ai, lambda s: any(st["error_code"] for st in s["active_task"]["steps"]))
    assert s["active_task"]["steps"][1]["error_code"] == "FOCUS_MISMATCH"
    assert len(clicks(adapter)) == 2
    assert not [c for c in adapter.calls if c[0] in ("type_text", "press_keys")]


def test_a_page_without_an_address_is_asked_step_by_step(ai, provider, adapter) -> None:  # noqa: F811
    open_window(adapter, "chrome.exe", "Settings", "chrome://settings")
    provider.decisions = [press(1)]
    submit(ai)
    assert question(ai)["scope"] is None


# --- opening an app ------------------------------------------------------------------


@pytest.fixture
def writer(ai_state, adapter) -> None:  # noqa: F811
    ai_state.executor.ctx.catalog = {"writer": InstalledApp("writer", "Writer", "Writer!App")}
    adapter.launch_creates["Writer!App"] = "writer.exe"
    launch = adapter.launch_app

    def launched(launch_id: str) -> None:
        launch(launch_id)
        w = adapter.windows[-1]
        adapter.windows[-1] = replace(w, title="Document 1 - Writer")
        adapter.elements[w.hwnd] = [button(1, "Seven")]

    adapter.launch_app = launched


def test_one_ok_opens_the_app_and_works_in_it(ai, provider, adapter, writer) -> None:  # noqa: F811
    provider.decisions = [act("open_application", '{"app": "writer"}'), press(1), done()]
    submit(ai)
    a = question(ai)
    assert a["scope"] == {"kind": "app", "name": "Writer", "opens": True}
    reply(ai, a)
    finished(ai)
    assert len(clicks(adapter)) == 1


def test_an_ok_to_open_only_opens(ai, provider, adapter, writer) -> None:  # noqa: F811
    provider.decisions = [act("open_application", '{"app": "writer"}'), press(1)]
    submit(ai)
    reply(ai, question(ai), "approve")
    a = wait_until(
        ai,
        lambda s: (
            bool(s["pending_approvals"])
            and s["pending_approvals"][0]["scope"]
            == {"kind": "app", "name": "Writer", "opens": False}
        ),
    )
    assert a


def test_a_program_that_jumps_in_front_gets_nothing(ai, provider, adapter, writer) -> None:  # noqa: F811
    launch = adapter.launch_app

    def interrupted(launch_id: str) -> None:
        launch(launch_id)
        adapter.windows.pop()
        chat = open_window(adapter, "chat.exe", "New message")
        assert chat

    adapter.launch_app = interrupted
    provider.decisions = [act("open_application", '{"app": "writer"}'), press(1)]
    submit(ai)
    reply(ai, question(ai))
    a = wait_until(
        ai,
        lambda s: (
            bool(s["pending_approvals"]) and s["pending_approvals"][0]["tool"] == "click_element"
        ),
    )["pending_approvals"][0]
    assert a["scope"]["name"] == "Chat" and clicks(adapter) == []


# --- routines and the record ------------------------------------------------------------


def test_a_routine_asks_once_too(ai, provider, adapter, calc) -> None:  # noqa: F811
    provider.decisions = [press(1), press(5), done()]
    tid = submit(ai, "add the numbers")
    reply(ai, question(ai))
    finished(ai)
    cmd(ai, "routine.save", {"task_id": tid, "name": "Sum up"})
    rid = ai.get("/v1/routines").json()["routines"][0]["routine_id"]
    before = len(clicks(adapter))
    cmd(ai, "routine.run", {"routine_id": rid})
    a = question(ai)
    assert a["scope"]["name"] == "Calc" and len(clicks(adapter)) == before
    reply(ai, a)
    finished(ai)
    assert len(clicks(adapter)) == before + 2


def test_the_record_says_who_allowed_what(ai, provider, adapter, calc, tmp_path) -> None:  # noqa: F811
    provider.decisions = [press(1), press(5), done()]
    submit(ai)
    reply(ai, question(ai))
    finished(ai)
    lines = [
        json.loads(line)
        for line in (tmp_path / "logs" / "audit.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    given = next(x for x in lines if x["event"] == "approval")
    assert (given["decision"], given["scope"]) == ("approve_task", "Calc")
    used = [x for x in lines if x["event"] == "tool_call" and x["tool"] == "click_element"]
    assert [x.get("allowed") for x in used] == ["Calc for this task"] * 2


@pytest.mark.parametrize(
    "address",
    ["https://relay.example/home", f"http://127.0.0.1:{PORT}/", f"http://localhost:{PORT}/home"],
)
def test_never_for_the_jarvis_page_itself(ai, ai_state, provider, adapter, address) -> None:  # noqa: F811
    """There the AI could press OK on its own questions."""
    ai_state.tasks.own_pages = own_pages("https://relay.example", PORT)
    open_window(adapter, "chrome.exe", "JARVIS", address)
    provider.decisions = [press(1)]
    submit(ai)
    a = question(ai)
    assert a["scope"] is None
    assert reply(ai, a, ok=False)["payload"]["code"] == "APPROVAL_MISMATCH"


def test_a_started_jarvis_knows_its_own_pages(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr("jarvis_desktop.security.secrets.get_api_keys", dict)
    settings = Settings(data_dir=tmp_path, relay="https://relay.example", port=_free_port())
    runtime = Runtime(settings, use_fake=True)
    try:
        port = runtime.settings.port
        assert runtime.state.tasks.own_pages == own_pages("https://relay.example", port)
        assert len(runtime.state.tasks.own_pages) == 3
    finally:
        runtime.close()
