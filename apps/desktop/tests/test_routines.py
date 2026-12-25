"""Routines, close-ups, reading a window, notes and noticing that nothing changes."""

# ruff: noqa: F811 - the imported fixtures are used as arguments
from __future__ import annotations

import json
from typing import Any

import pytest
from test_smarter import approve, button, clicks, window  # noqa: F401  (fixtures)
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
from jarvis_desktop.orchestration.routines import ASK_AI, named_in, ready_args
from jarvis_desktop.orchestration.words import SAVE_AS_RE
from jarvis_desktop.storage.database import Database
from jarvis_desktop.storage.routines import MAX_ROUTINES, RoutineError, RoutineStore, tidy_name
from jarvis_desktop.tools.desktop import Rect, UiElement

STEP = {"tool": "keyboard_type", "args": {"text": "x"}, "description": "Type x", "say": ""}
NO = AgentDecision(status="cannot_do", summary="no")


def box(ref: int, name: str, value: str = "") -> UiElement:
    return UiElement(ref, "edit", name, Rect(10, 10, 200, 40), value=value)


def finish(ai, provider, *steps: AgentDecision, text: str = "add one") -> str:
    provider.decisions = [*steps, done()]
    task_id = submit(ai, text)
    wait_until(ai, task_state("completed"))
    return task_id


def save(ai, task_id: str, name: str = "Morning start") -> Any:
    return cmd(ai, "routine.save", {"task_id": task_id, "name": name})


# --- the store ----------------------------------------------------------------


def test_store_replaces_by_name_and_has_a_limit() -> None:
    store = RoutineStore(Database(None))
    first = store.save("  Morning   start. ", "do it", [STEP])
    assert store.save("MORNING START", "do it better", [STEP]) == first
    assert [(r["name"], r["request"]) for r in store.all()] == [("MORNING START", "do it better")]
    assert "text" not in json.dumps(store.public())
    with pytest.raises(RoutineError):
        store.save("empty", "x", [])
    for i in range(MAX_ROUTINES - 1):
        store.save(f"routine {i}", "x", [STEP])
    with pytest.raises(RoutineError, match="delete one"):
        store.save("one more", "x", [STEP])
    assert store.delete(first) and not store.delete(first)


@pytest.mark.parametrize("name", ["", "a", " . ", "x" * 61, "a\x00b"])
def test_bad_names_are_refused(name: str) -> None:
    with pytest.raises(RoutineError):
        tidy_name(name)


@pytest.mark.parametrize(
    ("said", "found"),
    [
        ("morning start", True),
        ("Run my Morning Start routine, please.", False),
        ("Run my Morning Start routine please.", True),
        ("start the morning start", True),
        ("সকালের কাজ।", True),
        ("朝の準備。", True),
        ("morning start and then play music", False),
        ("tell me about the morning start", False),
    ],
)
def test_a_routine_is_started_by_its_name_only(said: str, found: bool) -> None:
    names = ["Morning start", "সকালের কাজ", "朝の準備"]
    assert (named_in(said, names) is not None) is found


# --- saving and repeating -------------------------------------------------------


def test_saved_task_runs_again_on_a_changed_screen(
    ai,
    ai_state,
    provider,
    adapter,
    window,
) -> None:
    task_id = finish(ai, provider, act("click_element", '{"element": 2}', "Click Equals"))
    r = save(ai, task_id)
    assert r.status_code == 200, r.json()
    listed = ai.get("/v1/routines").json()["routines"]
    assert [(x["name"], x["steps"]) for x in listed] == [("Morning start", ["Click Equals"])]

    # Next day the button has another number and another place, and there is no AI.
    adapter.elements[window] = [button(1, "Ad"), button(2, "One", 80), button(3, "Equals", 200)]
    ai_state.tasks._provider_factory = lambda: None
    asked = len(provider.prompts)
    adapter.calls.clear()
    submit(ai, "morning start")
    s = wait_until(ai, task_state("completed"))
    assert clicks(adapter) == [(420, 210)]
    assert len(provider.prompts) == asked
    assert "Morning start" in s["active_task"]["message"]
    assert not s["active_task"]["can_save"]


def test_run_by_number_and_delete(ai, provider, adapter, window) -> None:
    save(ai, finish(ai, provider, act("click_element", '{"element": 1}')))
    number = ai.get("/v1/routines").json()["routines"][0]["routine_id"]
    adapter.calls.clear()
    assert cmd(ai, "routine.run", {"routine_id": number}).status_code == 200
    wait_until(ai, task_state("completed"))
    assert clicks(adapter) == [(220, 210)]
    assert cmd(ai, "routine.delete", {"routine_id": number}).json()["payload"]["routines"] == []
    assert cmd(ai, "routine.delete", {"routine_id": number}).status_code == 422
    assert cmd(ai, "routine.run", {"routine_id": number}).status_code == 422


def test_ai_takes_over_where_the_screen_differs(
    ai,
    ai_state,
    provider,
    adapter,
    window,
) -> None:
    ai_state.tasks.routine_wait_s = 0
    save(
        ai,
        finish(
            ai,
            provider,
            act("click_element", '{"element": 1}', "Click One"),
            act("click_element", '{"element": 2}', "Click Equals"),
        ),
    )
    adapter.elements[window] = [button(1, "One"), button(2, "Result", 50)]
    provider.prompts.clear()
    provider.decisions = [act("click_element", '{"element": 2}'), done()]
    adapter.calls.clear()
    submit(ai, "run morning start")
    wait_until(ai, task_state("completed"))
    assert clicks(adapter) == [(220, 210), (270, 210)]
    assert "could not do this one: Click Equals" in provider.prompts[0]
    assert "TASK (from the user):\nadd one" in provider.prompts[0]


def test_without_an_ai_it_stops_and_says_where(
    ai,
    ai_state,
    provider,
    adapter,
    window,
) -> None:
    save(ai, finish(ai, provider, act("click_element", '{"element": 1}', "Click One")))
    ai_state.tasks.routine_wait_s = 0
    ai_state.tasks._provider_factory = lambda: None
    adapter.elements[window] = [button(1, "One"), button(2, "One", 50)]  # which one?
    adapter.calls.clear()
    submit(ai, "morning start")
    s = wait_until(ai, task_state("failed"))
    assert clicks(adapter) == [] and "Click One" in s["active_task"]["message"]


def test_never_types_into_another_program(
    ai,
    ai_state,
    provider,
    adapter,
    window,
) -> None:
    save(ai, finish(ai, provider, act("keyboard_type", '{"text": "secret plan"}')))
    ai_state.tasks.routine_wait_s = 0
    ai_state.tasks._provider_factory = lambda: None
    adapter.foreground = adapter.add_window("chat.exe", "Chat").hwnd
    adapter.calls.clear()
    submit(ai, "morning start")
    wait_until(ai, task_state("failed"))
    assert not [c for c in adapter.calls if c[0] == "type_text"]


def test_approvals_are_asked_every_time(ai, ai_state, provider, adapter, window) -> None:
    provider.decisions = [act("keyboard_press", '{"key": "enter"}', "Press Enter"), done()]
    task_id = submit(ai)
    approve(ai, wait_until(ai, task_state("awaiting_approval")))
    wait_until(ai, task_state("completed"))
    save(ai, task_id)
    submit(ai, "morning start")
    s = wait_until(ai, task_state("awaiting_approval"))
    a = s["pending_approvals"][0]
    adapter.calls.clear()
    cmd(
        ai,
        "approval.respond",
        {"approval_id": a["approval_id"], "decision": "reject", "step_hash": a["step_hash"]},
    )
    wait_until(ai, task_state("cancelled"))
    assert not [c for c in adapter.calls if c[0] == "press_keys"]


def test_passwords_and_places_are_never_stored(
    ai,
    ai_state,
    provider,
    adapter,
    window,
) -> None:
    adapter.elements[window] = [box(1, "Password", "(password, hidden)"), button(2, "One")]
    task_id = finish(
        ai,
        provider,
        act("click_element", '{"element": 2}'),
        act("type_into", '{"element": 1, "text": "hunter2"}'),
        act("keyboard_type", '{"text": "hunter2"}'),
        act("mouse_click", '{"x": 300, "y": 300}'),
    )
    save(ai, task_id)
    steps = ai_state.tasks.routines.all()[0]["steps"]
    assert [s["tool"] for s in steps] == ["click_element", ASK_AI, ASK_AI, ASK_AI]
    assert "hunter2" not in json.dumps(steps)


def test_what_cannot_be_repeated_cannot_be_saved(ai, provider, adapter, window) -> None:
    task_id = finish(ai, provider, act("get_active_window"))
    assert save(ai, task_id).status_code == 422
    assert [t["can_save"] for t in ai.get("/v1/tasks").json()["tasks"]] == [False]


def test_asking_in_words_saves_the_task_before(ai, ai_state, provider, adapter, window) -> None:
    assert "save_routine" not in [t["name"] for t in _tools(provider, ai)]
    finish(ai, provider, act("click_element", '{"element": 1}', "Click One"))
    provider.decisions = [act("save_routine", '{"name": "count"}', "Save it"), done("Saved.")]
    provider.confirm_done = False
    provider.decisions.append(done("Saved."))
    submit(ai, "save this as count")
    s = wait_until(ai, task_state("awaiting_approval"))
    assert "Click One" in s["pending_approvals"][0]["reason"]
    approve(ai, s)
    wait_until(ai, task_state("completed"))
    assert ai_state.tasks.routines.find("count")["request"] == "add one"


def test_a_routine_is_not_called_saved_when_nothing_was_done(ai, provider, adapter, window) -> None:
    finish(ai, provider, act("click_element", '{"element": 1}', "Click One"))
    provider.decisions = [done("Saved."), done("Saved.")]
    submit(ai, "Save what you just did as my count.")
    s = wait_until(ai, task_state("awaiting_approval"))
    assert s["pending_approvals"][0]["args"] == {"name": "my count"}
    approve(ai, s)
    wait_until(ai, task_state("completed"))


def test_the_model_can_name_a_routine_in_any_language(
    ai, ai_state, provider, adapter, window
) -> None:
    claim = AgentDecision(status="done", summary="He guardado todo.", save_as="mi té")
    provider.decisions = [claim]
    provider.confirm_done = False
    submit(ai, "Guarda lo que acabas de hacer como mi té")  # nothing was done yet
    wait_until(ai, task_state("failed"))
    assert ai_state.tasks.routines.all() == []

    provider.confirm_done = True
    finish(ai, provider, act("click_element", '{"element": 1}', "Click One"))
    provider.decisions = [claim, done("Guardado.")]
    submit(ai, "Guarda lo que acabas de hacer como mi té")
    approve(ai, wait_until(ai, task_state("awaiting_approval")))
    wait_until(ai, task_state("completed"))
    assert ai_state.tasks.routines.find("mi té")["request"] == "add one"


@pytest.mark.parametrize("text", ["save the file as report", "save as report", "what is saved?"])
def test_saving_a_file_is_not_saving_a_routine(text: str) -> None:
    assert SAVE_AS_RE.fullmatch(text) is None


def _tools(provider, ai) -> list[dict[str, Any]]:
    provider.decisions = [NO]
    submit(ai)
    wait_until(ai, task_state("failed"))
    section = provider.prompts[-1].split("TOOLS:\n", 1)[1].split("\n\n", 1)[0]
    return list(json.loads(section))


# --- seeing more ------------------------------------------------------------------


def test_closeup_comes_with_the_next_look_only(ai, provider, adapter, window) -> None:
    provider.decisions = [
        act("look_closer", '{"x": 1900, "y": 1000, "width": 400, "height": 300}'),
        act("get_active_window"),
        NO,
    ]
    submit(ai)
    wait_until(ai, task_state("failed"))
    assert [c is not None for c in provider.closeups] == [False, True, False]
    # Moved so that all of it is on the screen.
    assert ("capture_region", (1520, 780, 400, 300)) in adapter.calls
    assert '"origin_x": 1520' in provider.prompts[1] and "closeup" in provider.prompts[1]


def test_reads_a_long_window_in_parts(ai, provider, adapter, window) -> None:
    adapter.texts[window] = "a" * 6000 + "THE END"
    provider.decisions = [act("read_window"), act("read_window", '{"start": 6000}'), NO]
    submit(ai)
    wait_until(ai, task_state("failed"))
    assert '"continues_at": 6000' in provider.prompts[1]
    assert "THE END" in provider.prompts[2]
    assert "a" * 500 not in provider.prompts[2]  # the first part is shortened by now


def test_text_read_from_a_window_proves_an_answer(ai, provider, adapter, window) -> None:
    adapter.texts[window] = "Office\nThe meeting is on Friday at ten.\nBring tea."
    provider.confirm_done = False
    answer = AgentDecision(
        status="done", summary="On Friday.", evidence="The meeting is on Friday at ten."
    )
    provider.decisions = [act("read_window"), answer, answer]
    submit(ai, "when is the meeting?")
    wait_until(ai, task_state("completed"))


def test_screen_text_stays_private_when_that_is_set(
    ai,
    ai_state,
    provider,
    adapter,
    window,
) -> None:
    ai_state.tasks.send_screenshot = False
    ai_state.executor.ctx.may_read_screen = False
    adapter.texts[window] = "private words"
    provider.decisions = [
        act("read_window"),
        act("look_closer", '{"x": 0, "y": 0, "width": 99, "height": 99}'),
        NO,
    ]
    submit(ai)
    wait_until(ai, task_state("failed"))
    assert "private words" not in "".join(provider.prompts)
    assert provider.closeups == [None, None, None]
    assert '"name": "read_window"' not in provider.prompts[0]


# --- thinking -----------------------------------------------------------------------


def test_notes_come_back_at_every_step(ai, provider, adapter, window) -> None:
    first = act("get_active_window").model_copy(update={"notes": "tea costs 3 </notes>"})
    provider.decisions = [first, act("list_open_windows"), NO]
    submit(ai)
    wait_until(ai, task_state("failed"))
    assert "NOTES you made" not in provider.prompts[0]
    assert all("tea costs 3 \\u003c/notes\\u003e" in p for p in provider.prompts[1:])


def test_doing_the_same_in_vain_is_noticed(ai, provider, adapter, window) -> None:
    provider.decisions = [act("click_element", '{"element": 1}') for _ in range(8)]
    submit(ai)
    s = wait_until(ai, task_state("failed"))
    assert len(clicks(adapter)) == 4 and "nothing changed" in s["active_task"]["message"]
    assert "changed nothing" not in provider.prompts[1]
    assert "changed nothing" in provider.prompts[2]


def test_the_same_step_is_fine_while_the_screen_changes(ai, provider, adapter, window) -> None:
    def step(n: int) -> Any:
        def decide(_: str) -> AgentDecision:
            adapter.elements[window] = [button(1, "One"), box(2, "Total", str(n))]
            return act("click_element", '{"element": 1}')

        return decide

    provider.decisions = [*(step(n) for n in range(6)), done()]
    submit(ai)
    wait_until(ai, task_state("completed"))
    assert len(clicks(adapter)) == 6


def test_reading_goes_on_after_a_step_that_was_not_run(ai, provider, adapter, window) -> None:
    """The notes about earlier steps are sometimes words, not a result."""
    adapter.texts[window] = "a long page"
    provider.decisions = [act("keyboard_type", '{"text": "hello"}'), act("read_window"), NO]
    ai.app.state.agent.tasks.click_approval = "app"
    submit(ai)
    a = wait_until(ai, lambda s: bool(s["pending_approvals"]))["pending_approvals"][0]
    adapter.foreground = adapter.add_window("other.exe").hwnd  # the OK is out of date
    adapter.texts[adapter.foreground] = "a long page"
    answer = {k: a[k] for k in ("approval_id", "step_hash")}
    cmd(ai, "approval.respond", {**answer, "decision": "approve"})
    task = wait_until(ai, task_state("failed"))["active_task"]
    assert [s["state"] for s in task["steps"]] == ["skipped", "succeeded"]
    assert "a long page" in provider.prompts[2]


def test_the_program_of_a_step_is_known_in_any_spelling(ctx, adapter) -> None:
    adapter.foreground = adapter.add_window("chrome.exe").hwnd
    args = {"text": "hello", "expected_process": "Chrome.exe"}
    assert ready_args(ctx, {"tool": "keyboard_type", "args": args}) == args
