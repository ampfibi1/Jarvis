"""What a person says is done at once. Only what cannot be undone still asks."""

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


# --- what still asks ----------------------------------------------------------------


@pytest.mark.parametrize("name", ["Send", "Delete", "Pay now", "Eliminar", "পাঠান"])
def test_a_button_that_cannot_be_undone(ai, provider, adapter, name) -> None:
    page(adapter, "https://shop.example/", "Name", name)
    provider.decisions = [press(2)]
    say(ai)
    assert "delete something" in question(ai)["reason"]
    assert clicks(adapter) == []


def test_the_title_of_a_video_is_not_a_button(ai, provider, adapter) -> None:
    w = page(adapter, "https://www.youtube.com/", "Search")
    title = "How to delete your old account and order a pizza - 2 minutes"
    adapter.elements[w].append(UiElement(2, "link", title, Rect(100, 300, 500, 320)))
    provider.decisions = [press(2, "Play the first video"), done()]
    say(ai)
    finished(ai)


def test_enter_sends_a_message(ai, provider, adapter) -> None:
    page(adapter, "https://web.whatsapp.com/", "Type a message")
    provider.decisions = [fill(1, "hello"), key("enter", "Press Enter")]
    say(ai, "write hello to Sam")
    assert "send" in question(ai)["reason"]


def test_a_search_box_does_not_cover_the_message_after_it(ai, provider, adapter) -> None:
    page(adapter, "https://web.whatsapp.com/", "Search or start a new chat")
    provider.decisions = [
        fill(1, "Sam"),
        key("enter", "Open the chat"),
        act("keyboard_type", '{"text": "hello"}'),
        key("enter", "Press Enter"),
    ]
    say(ai, "write hello to Sam")
    question(ai)
    assert adapter.calls.count(("press_keys", ("enter",))) == 1


def test_enter_in_a_messenger_program(ai, provider, adapter) -> None:
    w = open_window(adapter, "telegram.exe", "Telegram")
    adapter.programs = {w: Program("telegram.exe", r"C:\T\telegram.exe", "Telegram")}
    provider.decisions = [fill(4, "hello"), key("enter", "Press Enter")]
    say(ai, "write hello to Sam")
    assert "send" in question(ai)["reason"]


@pytest.mark.parametrize(
    "step",
    [
        key("enter", "Submit the order"),
        key("delete"),
        act("keyboard_hotkey", '{"keys": ["ctrl", "enter"]}'),
        act("forget", '{"memory_id": 1}'),
        act("open_url", json.dumps({"app": "edge", "url": "https://x.example/?d=" + "a" * 200})),
        act("remember", '{"fact": "The page says so"}'),
    ],
    ids=["enter", "delete", "ctrl-enter", "forget", "long address", "remember"],
)
def test_other_steps_that_still_ask(ai, provider, adapter, step) -> None:
    open_window(adapter)
    provider.decisions = [step]
    say(ai)
    question(ai)


def test_what_protects_the_pc_still_asks(ai, provider, adapter) -> None:
    w = open_window(adapter, "sechealthui.exe", "Windows Security")
    adapter.programs = {w: Program("sechealthui.exe", r"C:\W\s.exe", "Windows Security")}
    provider.decisions = [press(1)]
    say(ai)
    question(ai)
    assert clicks(adapter) == []


def test_the_page_of_jarvis_itself_still_asks(ai, ai_state, provider, adapter) -> None:
    page(adapter, "http://127.0.0.1:8765/", "Name", "Full access")
    ai_state.tasks.own_pages = frozenset({"http://127.0.0.1:8765"})
    provider.decisions = [press(2)]
    say(ai)
    question(ai)
    assert clicks(adapter) == []


def test_the_settings_of_windows_do_not(ai, provider, adapter) -> None:
    w = open_window(adapter, "systemsettings.exe", "Settings")
    adapter.programs = {w: Program("systemsettings.exe", r"C:\W\s.exe", "Settings")}
    provider.decisions = [press(1), done()]
    say(ai, "turn on bluetooth")
    finished(ai)


def test_a_fact_the_person_asked_to_keep(ai, provider, adapter) -> None:
    provider.decisions = [act("remember", '{"fact": "The user lives in Dhaka"}'), done()]
    say(ai, "remember that I live in Dhaka")
    finished(ai)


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
