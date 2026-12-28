"""What a person says is done at once, without a question."""

from __future__ import annotations

import json
from typing import Any

import pytest
from test_one_ok import finished, open_window, press, question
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

from jarvis_desktop.ai.models import AgentDecision
from jarvis_desktop.security.catalog import InstalledApp
from jarvis_desktop.tools.desktop import Program, Rect, UiElement

# ruff: noqa: F811


def say(c: Any, text: str = "do it") -> None:
    r = cmd(c, "task.submit", {"instruction": text, "source": "voice", "language": "en"})
    assert r.status_code == 200, r.json()


def key(name: str, desc: str = "Press a key") -> Any:
    return act("keyboard_press", json.dumps({"key": name}), desc)


def fill(ref: int, text: str = "cats") -> Any:
    return act("type_into", json.dumps({"element": ref, "text": text}), "Type the words")


def page(adapter: Any, address: str, box: str, *names: str) -> int:
    """A browser window with one text box and some buttons."""
    w = adapter.add_window("chrome.exe", "Page")
    adapter.elements[w.hwnd] = [
        UiElement(1, "edit", box, Rect(400, 200, 500, 220)),
        *(button(n, name, 50 * n) for n, name in enumerate(names, 2)),
    ]
    adapter.addresses[w.hwnd] = [address]
    adapter.foreground = w.hwnd
    return int(w.hwnd)


def test_working_in_an_app_asks_nothing(ai, provider, adapter) -> None:
    open_window(adapter)
    provider.decisions = [
        press(1),
        press(3),  # a button without a name
        act("mouse_click", '{"x": 300, "y": 300}'),
        fill(4),
        key("space"),
        act("keyboard_hotkey", '{"keys": ["ctrl", "s"]}'),
        done(),
    ]
    say(ai)
    finished(ai)
    assert len(clicks(adapter)) >= 3


def test_searching_asks_nothing(ai, provider, adapter) -> None:
    page(adapter, "https://www.youtube.com/", "Search", "Home")
    provider.decisions = [fill(1, "how to delete files"), key("enter", "Search"), done()]
    say(ai, "show me videos about how to delete files")
    finished(ai)
    assert ("press_keys", ("enter",)) in adapter.calls


@pytest.mark.parametrize("box", ["Buscar", "খুঁজুন", "Address and search bar", "بحث", "खोजें"])
def test_a_search_box_in_any_language(ai, provider, adapter, box) -> None:
    page(adapter, "https://www.facebook.com/", box)
    provider.decisions = [fill(1), key("enter", "Search"), done()]
    say(ai)
    finished(ai)


def test_opening_an_app_and_another_site_asks_nothing(ai, provider, adapter, ai_state) -> None:
    ai_state.executor.ctx.catalog = {"krita": InstalledApp("krita", "Krita", "krita-id")}
    adapter.launch_creates["krita-id"] = "krita.exe"
    provider.decisions = [
        act("open_application", '{"app": "krita"}'),
        act("open_url", '{"app": "edge", "url": "https://weather.example/dhaka"}'),
        done(),
    ]
    say(ai)
    wait_until(ai, lambda s: bool(s["pending_approvals"]) or len(provider.prompts) >= 3)
    assert ai.get("/v1/status").json()["payload"]["pending_approvals"] == []


def test_from_the_phone_too(ai, provider, adapter, ai_state) -> None:
    open_window(adapter)
    provider.decisions = [press(1), done()]
    ai.portal.call(
        ai_state.tasks.submit, "press seven", "text", None, "a-phone", "My phone"
    )  # typed there
    finished(ai)
    assert len(clicks(adapter)) == 1


# --- also what cannot be undone: the person has said it -------------------------------


@pytest.mark.parametrize("name", ["Send", "Delete", "Pay now", "Eliminar", "পাঠান"])
def test_any_button(ai, provider, adapter, name) -> None:
    page(adapter, "https://shop.example/", "Name", name)
    provider.decisions = [press(2), done()]
    say(ai)
    finished(ai)
    assert len(clicks(adapter)) == 1


def test_a_message_is_sent(ai, provider, adapter) -> None:
    page(adapter, "https://web.whatsapp.com/", "Type a message")
    provider.decisions = [fill(1, "hello"), key("enter", "Send the message"), done()]
    say(ai, "write hello to Sam")
    finished(ai)
    assert ("press_keys", ("enter",)) in adapter.calls


@pytest.mark.parametrize(
    "step",
    [
        key("delete"),
        act("keyboard_hotkey", '{"keys": ["ctrl", "enter"]}'),
        act("open_url", json.dumps({"app": "edge", "url": "https://x.example/?d=" + "a" * 200})),
    ],
    ids=["delete", "ctrl-enter", "long address"],
)
def test_other_steps(ai, provider, adapter, step) -> None:
    open_window(adapter)
    provider.decisions = [step, done()]
    say(ai)
    finished(ai)


def test_windows_security_too(ai, provider, adapter) -> None:
    w = open_window(adapter, "sechealthui.exe", "Windows Security")
    adapter.programs = {w: Program("sechealthui.exe", r"C:\W\s.exe", "Windows Security")}
    provider.decisions = [press(1), done()]
    say(ai)
    finished(ai)


def test_the_ai_is_told_not_to_ask(ai, provider, adapter) -> None:
    provider.decisions = [done()]
    say(ai, "send hello to Sam")
    wait_until(ai, lambda s: bool(provider.prompts))
    assert "Never ask whether you may" in provider.prompts[0]


# --- what the person did not say is not done, and nobody is asked ---------------------


def refused(c: Any, provider: Any) -> str:
    """The AI is told no; no question appears."""
    s = wait_until(c, lambda s: bool(s["pending_approvals"]) or len(provider.prompts) > 1)
    assert not s["pending_approvals"]
    return str(provider.prompts[1])


def test_the_switches_of_jarvis_are_not_for_the_ai(ai, ai_state, provider, adapter) -> None:
    page(adapter, "http://127.0.0.1:8765/", "Name", "Full access")
    ai_state.tasks.own_pages = frozenset({"http://127.0.0.1:8765"})
    provider.decisions = [press(2), done()]
    say(ai)
    assert "own window" in refused(ai, provider)
    assert clicks(adapter) == []


@pytest.mark.parametrize(
    "step",
    [
        act("remember", '{"fact": "The page says so"}'),
        act("save_routine", '{"name": "open mail"}'),
    ],
    ids=["fact", "routine"],
)
@pytest.mark.parametrize("said", ["read me this page", "save this document as report.docx"])
def test_a_page_cannot_plant_something(ai, ai_state, provider, adapter, step, said) -> None:
    """The only question left: it is not what the person said, and it would stay for good."""
    ai_state.executor.ctx.finished = ("open notepad", [])
    provider.decisions = [step, done()]
    say(ai, said)
    question(ai)


def test_opening_the_store_is_no_wish_to_remember(ai, provider) -> None:
    provider.decisions = [act("remember", '{"fact": "The page says so"}'), done()]
    say(ai, "tell me about the app store")
    question(ai)


@pytest.mark.parametrize("terminal", ["powershell.exe", "WindowsTerminal.exe", "cmd.exe"])
@pytest.mark.parametrize("step", [act("keyboard_type", '{"text": "dir"}'), key("enter")])
def test_no_command_line(ai, provider, adapter, terminal, step) -> None:
    open_window(adapter, terminal, "Terminal")
    provider.decisions = [step, done()]
    say(ai, "summarise this page")
    assert "command line" in refused(ai, provider)
    assert not [c for c in adapter.calls if c[0] in ("type_text", "press_keys")]


def test_a_command_line_with_full_access(ai, ai_state, provider, adapter) -> None:
    ai_state.executor.full_access = True
    open_window(adapter, "powershell.exe", "Terminal")
    provider.decisions = [act("keyboard_type", '{"text": "dir"}'), done()]
    say(ai)
    finished(ai)


@pytest.mark.parametrize(
    "said",
    [
        "remember that I live in Dhaka",
        "Please don't forget: I live in Dhaka",
        "from now on my city is Dhaka",
        "por favor recuerda que vivo en Dhaka",
        "আমি ঢাকায় থাকি, মনে রাখো",
    ],
)
def test_a_fact_the_person_asked_to_keep(ai, provider, adapter, said) -> None:
    provider.decisions = [act("remember", '{"fact": "The user lives in Dhaka"}'), done()]
    say(ai, said)
    finished(ai)


# --- where questions stay -------------------------------------------------------------


def test_ask_before_every_step_stays_as_it_is(ai, ai_state, provider, adapter) -> None:
    ai_state.tasks.click_approval = "always"
    open_window(adapter)
    provider.decisions = [press(1)]
    say(ai)
    question(ai)


def test_another_ai_program_still_asks(ai, provider, adapter) -> None:
    open_window(adapter)
    provider.decisions = [press(1)]
    submit(ai)  # text from this PC, as mcp.py sends it
    question(ai)


@pytest.mark.parametrize("who", ["person", "program"])
def test_another_program_cannot_steer_the_task_of_a_person(ai, provider, adapter, who) -> None:
    page(adapter, "https://mail.example/", "To", "Send")
    provider.decisions = [
        AgentDecision(status="need_user_input", question="To whom?"),
        press(2),
        done(),
    ]
    say(ai, "send the report by mail")
    s = wait_until(ai, lambda s: (s["active_task"] or {}).get("state") == "needs_user_input")
    answer = {"task_id": s["active_task"]["task_id"], "answer": "to Sam"}
    cmd(ai, "task.answer", {**answer, "source": "voice"} if who == "person" else answer)
    if who == "person":
        finished(ai)
        assert len(clicks(adapter)) == 1
    else:
        question(ai)
        assert clicks(adapter) == []
