"""The user talks while JARVIS works: the task goes on with the new words."""

from __future__ import annotations

import asyncio

import pytest
from test_tasks import (  # noqa: F401  (fixtures)
    act,
    ai,
    ai_state,
    allow,
    cmd,
    done,
    provider,
    submit,
    task_state,
    wait_until,
)

from jarvis_desktop.ai.models import AgentDecision


def answer(text: str) -> AgentDecision:
    return AgentDecision(status="answer", summary=text)


@pytest.fixture
def thinking(provider):  # noqa: F811
    """The model's first answer never comes; what was asked meanwhile is counted."""
    real, calls = provider.decide, []

    async def decide(prompt, screenshot, closeup=None):
        calls.append(prompt)
        if len(calls) == 1:
            await asyncio.sleep(60)
        return await real(prompt, screenshot, closeup)

    provider.decide = decide
    return calls


def test_words_said_while_the_model_thinks_are_used_at_once(ai, provider, thinking) -> None:  # noqa: F811
    provider.decisions = [answer("Dhaka.")]
    tid = submit(ai, "What is the capital of India?")
    wait_until(ai, lambda _: len(thinking) == 1)
    r = cmd(ai, "task.say", {"task_id": tid, "text": "I mean Bangladesh"})
    assert r.status_code == 200, r.json()
    s = wait_until(ai, task_state("completed"))
    assert s["active_task"]["message"] == "Dhaka."
    assert "I mean Bangladesh" not in thinking[0]
    assert "I mean Bangladesh" in thinking[1]
    assert "What is the capital of India?" in thinking[1]


def test_a_paused_task_goes_on_with_the_words(ai, provider, thinking) -> None:  # noqa: F811
    provider.decisions = [answer("Ok.")]
    tid = submit(ai, "one")
    wait_until(ai, lambda _: len(thinking) == 1)
    cmd(ai, "task.pause", {"task_id": tid})
    cmd(ai, "task.say", {"task_id": tid, "text": "two"})
    wait_until(ai, task_state("completed"))


def test_an_open_approval_is_void_after_the_user_talked(ai, provider, adapter) -> None:  # noqa: F811
    adapter.foreground = adapter.add_window("notepad.exe").hwnd
    provider.decisions = [act("keyboard_type", '{"text": "Hi Rahim"}'), answer("Ok, I left it.")]
    tid = submit(ai, "Write Hi Rahim")
    wait_until(ai, task_state("awaiting_approval"))
    cmd(ai, "task.say", {"task_id": tid, "text": "no, leave it"})
    s = wait_until(ai, task_state("completed"))
    assert s["pending_approvals"] == []
    assert not [c for c in adapter.calls if c[0] == "type_text"]
    assert s["active_task"]["steps"][0]["state"] == "skipped"
    assert "no, leave it" in provider.prompts[1]


def test_words_while_a_question_is_open_are_its_answer(ai, provider) -> None:  # noqa: F811
    provider.decisions = [
        AgentDecision(status="need_user_input", question="Which one?"),
        done("The red one."),
    ]
    tid = submit(ai, "Pick one")
    wait_until(ai, task_state("needs_user_input"))
    cmd(ai, "task.say", {"task_id": tid, "text": "the red one"})
    wait_until(ai, task_state("completed"))
    assert "USER ANSWERS TO YOUR QUESTIONS" in provider.prompts[1]


def test_nothing_can_be_said_to_a_finished_task(ai, provider) -> None:  # noqa: F811
    provider.decisions = [answer("4.")]
    tid = submit(ai, "2 + 2?")
    wait_until(ai, task_state("completed"))
    r = cmd(ai, "task.say", {"task_id": tid, "text": "and 3 + 3?"})
    assert r.json()["payload"]["code"] == "TASK_NOT_FOUND"


def test_a_plain_answer_takes_one_call(ai, provider) -> None:  # noqa: F811
    provider.decisions = [answer("Paris.")]
    submit(ai, "What is the capital of France?")
    s = wait_until(ai, task_state("completed"))
    assert s["active_task"]["message"] == "Paris."
    assert len(provider.prompts) == 1


def test_an_answer_after_a_step_still_has_to_be_proven(ai, provider, adapter) -> None:  # noqa: F811
    adapter.add_window("notepad.exe")
    provider.decisions = [act("get_active_window"), answer("It is open."), done("Checked.")]
    submit(ai, "Is Notepad open?")
    s = wait_until(ai, task_state("completed"))
    assert s["active_task"]["message"] == "Checked."
    assert "PROOF CHECK" in provider.prompts[-1]
