"""The words under the ball: what they say, and that the buttons do what they say."""

from __future__ import annotations

import sys
import time
import tkinter as tk
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from tkinter import ttk
from typing import Any

import pytest
from test_controller import agent  # noqa: F401 - a real agent in a thread

from jarvis_desktop import window_kit as kit
from jarvis_desktop.ai.fake import ScriptedProvider
from jarvis_desktop.ai.models import Transcript
from jarvis_desktop.note import Note, note_for, pending, time_left
from jarvis_desktop.voice.hearing import wav
from jarvis_desktop.voice.talk import TalkError, View


def status(state: str = "awaiting_approval", device: str = "this PC", **approval: Any) -> Any:
    a = {
        "approval_id": "a1",
        "task_id": "t1",
        "description": "Click Send.",
        "tool": "click_element",
        "args": {"name": "Send", "text": "আমি"},
        "reason": "this may send something (JARVIS_AI_CLICK_APPROVAL=app)",
        "scope": None,
        "target_window": {"title": "Inbox", "process": "mail.exe"},
        **approval,
    }
    task = {"task_id": "t1", "state": state, "origin_device": device}
    waiting = [a] if state == "awaiting_approval" else []
    return {"state": "ready", "active_task": task, "pending_approvals": waiting}


def test_a_risky_step_shows_exactly_what_will_happen() -> None:
    note = note_for(View("approval"), status())
    assert note is not None
    assert note.text == "Click Send."
    assert note.small == ("This may send something", "Window: Inbox (mail.exe)")
    assert note.exact == 'click_element {"name": "Send", "text": "আমি"}'
    assert [(b[0], b[1]) for b in note.buttons] == [("Reject", "reject"), ("Approve", "approve")]


def test_one_ok_for_an_app() -> None:
    scope = {"kind": "app", "name": "Calculator", "opens": False}
    note = note_for(View(), status(scope=scope))
    assert note is not None and note.text == "Let JARVIS work in Calculator for this task?"
    assert [b[1] for b in note.buttons] == ["reject", "approve", "approve_task"]
    site = {"kind": "website", "name": "example.com", "opens": False}
    assert "work on example.com" in str(note_for(View(), status(scope=site)))
    opens = {"kind": "app", "name": "Paint", "opens": True}
    assert "open Paint and work in it" in str(note_for(View(), status(scope=opens)))


def test_a_problem_does_not_hide_the_question() -> None:
    asked = status("needs_user_input")
    asked["active_task"]["question"] = "Where should I save it?"
    note = note_for(View(problem="I did not hear you."), asked)
    assert note is not None and note.text == "Where should I save it?"
    assert note.small == ("I did not hear you.",) and note.buttons[0][0] == "Answer"


def test_a_paused_task_says_so_and_can_go_on() -> None:
    paused = status("paused")
    view = View("working", heard="Open the calculator")
    held = note_for(view, {**paused, "control_owner": "human", "control_by": "Pixel"})
    assert held is not None and held.title == "Paused"
    assert "Pixel" in held.text and held.buttons == () and held.seconds is None
    for v in (view, View()):
        free = note_for(v, {**paused, "control_owner": "none", "control_by": None})
        assert free is not None and [b[1] for b in free.buttons] == ["continue"]
    assert note_for(View(), status("paused", "Pixel")) is None  # continued on the phone


def test_a_task_from_the_phone_is_answered_on_the_phone() -> None:
    assert note_for(View(), status(device="Pixel")) is None
    assert pending(status(device="Pixel")) is None


@pytest.mark.parametrize(
    ("view", "title", "text", "action"),
    [
        (View("listening"), "Listening", "Say what to do, in any language.", "end"),
        (View("hearing", reply="Done."), "Listening", "Done.", "end"),
        (View("thinking"), "One moment", "", "end"),
        (View("speaking", "Add 2 and 2", "It is 4."), "JARVIS", "It is 4.", "end"),
        (View(problem="No key.", help="ai"), "JARVIS", "No key.", "ai"),
        (View(problem="Muted.", help="microphone"), "JARVIS", "Muted.", "microphone"),
        (View(problem="Something went wrong."), "JARVIS", "Something went wrong.", "talk"),
    ],
)
def test_the_conversation(view: View, title: str, text: str, action: str) -> None:
    note = note_for(view, {"state": "ready"})
    assert note is not None
    assert (note.title, note.text, note.buttons[0][1]) == (title, text, action)


def test_nothing_is_shown_without_a_conversation() -> None:
    assert note_for(View(), {"state": "ready"}) is None
    assert note_for(View(), None) is None
    assert note_for(View(heard="Hi", reply="Hello."), {"state": "ready"}) is None


def test_the_words_make_room_while_jarvis_works() -> None:
    note = note_for(View("working", "Open the calculator"), status("executing"))
    assert note is not None and note.heard == "Open the calculator" and note.seconds


def test_a_question_stays_when_nobody_listens_any_more() -> None:
    asks = status("needs_user_input")
    asks["active_task"]["question"] = "Which file?"
    note = note_for(View(), asks)
    assert note is not None and note.text == "Which file?" and note.buttons[0][1] == "talk"


def test_a_long_answer_is_cut_at_a_word() -> None:
    note = note_for(View("speaking", reply="word " * 500), None)
    assert note is not None and len(note.text) <= 601 and note.text.endswith("word…")


def test_time_left() -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    ends = {"expires_at": (now + timedelta(seconds=75)).isoformat()}
    assert time_left(ends, now) == "1:15"
    assert time_left(ends, now + timedelta(minutes=5)) == "0:00"
    assert time_left({}, now) == ""


# --- with a real agent and a pretend desktop ------------------------------------------


def wait(check: Any, seconds: float = 10) -> Any:
    end = time.monotonic() + seconds
    while not (found := check()):
        assert time.monotonic() < end
        time.sleep(0.02)
    return found


def test_talking_and_an_ok_without_any_phone(agent: Any) -> None:  # noqa: F811
    from test_tasks import act, done

    c, runtime = agent
    provider = ScriptedProvider(
        [act("keyboard_press", '{"key": "enter"}', "Press Enter to send it"), done()],
        transcript=Transcript(text="Press Enter", language="en"),
    )
    runtime.provider = provider
    runtime.state.provider_factory = lambda: provider
    runtime.state.tasks.click_approval = "always"  # else nothing asks
    assert c.devices() == []
    talk = c.talk()._agent
    assert talk.status()["can_listen"]
    talk.voice("listening")
    assert talk.status()["voice"] == "listening"
    talk.voice("off")
    assert talk.status()["voice"] is None

    assert talk.transcribe(wav([bytes(1600)])) == ("Press Enter", "en")
    task_id = talk.submit("Press Enter", "en")
    asks = wait(lambda: pending(c.live_status()))
    assert asks["task_id"] == task_id
    assert note_for(View(), c.live_status())
    wrong = {**asks, "step_hash": "0" * 64}
    assert "does not match" in c.answer_approval(wrong, "approve")
    assert c.answer_approval(asks, "approve") is None
    wait(lambda: c.live_status()["active_task"]["state"] in ("completed", "failed"))
    assert c.live_status()["active_task"]["state"] == "completed"
    assert ("press_keys", ("enter",)) in runtime.adapter.calls


def test_a_phone_works_next_to_it(agent: Any) -> None:  # noqa: F811
    """The phone sees what was said at the PC and may answer it; its own tasks stay its own."""
    from test_controller import _pair
    from test_tasks import act, done

    from jarvis_desktop.client import AgentClient

    c, runtime = agent
    enter = act("keyboard_press", '{"key": "enter"}', "Press Enter to send it")
    provider = ScriptedProvider([enter, done("One."), enter, done("Two.")])
    runtime.provider = provider
    runtime.state.provider_factory = lambda: provider
    runtime.state.tasks.click_approval = "always"  # else nothing asks
    runtime.link.direct_online = True
    runtime.state.public_hostnames = ("pc.example.com",)
    paired = _pair(c.settings.port, "pc.example.com", c.start_pairing().code)
    credential = f"{paired['device_id']}.{paired['device_secret']}"
    phone = AgentClient(c.settings, token=credential)

    # Said at the PC, OK given on the phone.
    talk = c.talk()._agent
    talk.submit("Press Enter", "en")
    asks = wait(lambda: pending(c.live_status()))
    seen = phone.status()[1]["payload"]["pending_approvals"][0]
    assert seen["approval_id"] == asks["approval_id"]
    answer = {k: seen[k] for k in ("approval_id", "step_hash")} | {"decision": "approve"}
    assert phone.command("approval.respond", answer)[0] == 200
    wait(lambda: c.live_status()["active_task"]["message"] == "One.")

    # Said on the phone: the PC shows no question of its own.
    code, _body = phone.command("task.submit", {"instruction": "Press Enter", "source": "voice"})
    assert code == 200
    wait(lambda: c.live_status()["pending_approvals"])
    assert note_for(View(), c.live_status()) is None
    with pytest.raises(TalkError, match="Another task is in progress"):
        talk.submit("Open the calculator", "en")

    # Both listen: one stops, the other goes on.
    assert phone.command("voice.state", {"state": "listening"})[0] == 200
    talk.voice("listening")
    talk.voice("off")
    assert runtime.state.voice == "listening"


def test_going_on_after_a_phone_had_control(agent: Any) -> None:  # noqa: F811
    from test_tasks import act, done

    c, runtime = agent
    enter = act("keyboard_press", '{"key": "enter"}', "Press Enter to send it")
    provider = ScriptedProvider([enter, done("Sent.")])
    runtime.provider = provider
    runtime.state.provider_factory = lambda: provider
    runtime.state.tasks.click_approval = "always"  # else nothing asks
    c.talk()._agent.submit("Press Enter", "en")
    asks = wait(lambda: pending(c.live_status()))
    assert c.client.command("control.take")[0] == 200  # as a phone does
    assert c.client.command("control.release")[0] == 200
    assert c.answer_approval(asks, "approve") is None
    wait(lambda: c.live_status()["active_task"]["state"] == "paused")
    note = note_for(View(), c.live_status())
    assert note is not None and note.buttons[0][1] == "continue"
    assert c.resume_task() is None
    wait(lambda: c.live_status()["active_task"]["state"] == "completed")
    assert "finished" in c.resume_task()


def test_the_agents_own_words_for_a_problem(agent: Any) -> None:  # noqa: F811
    c, _runtime = agent
    talk = c.talk()._agent
    with pytest.raises(TalkError, match=r"No AI key is set up on the PC\."):
        talk.transcribe(wav([bytes(1600)]))
    assert c.stop()
    with pytest.raises(TalkError, match="Emergency stop is active"):
        talk.submit("Open the calculator", "en")


# --- the window ------------------------------------------------------------------------


@pytest.fixture(scope="module")
def shared() -> Iterator[Any]:
    """One for all tests: Tk does not start twice reliably in one program."""
    Window: Any
    if sys.platform == "darwin":
        from jarvis_desktop.island_mac import MacNote as Window
    else:
        from jarvis_desktop.note_window import NoteWindow as Window
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("no screen here")
    root.withdraw()
    kit.setup(root)
    pressed: list[Any] = []
    w = Window(root, lambda action, approval: pressed.append((action, approval)))
    w.top.deiconify = lambda: None  # type: ignore[method-assign]  # never on the user's screen
    w.pressed = pressed  # type: ignore[attr-defined]
    yield w
    kit._pictures.clear()
    root.destroy()


@pytest.fixture
def window(shared: Any) -> Any:
    shared.pressed.clear()
    shared.show(None)
    return shared


def buttons(parent: tk.Misc) -> list[ttk.Button]:
    found = [w for w in parent.winfo_children() if isinstance(w, ttk.Button)]
    for w in parent.winfo_children():
        found += buttons(w)
    return found


def test_an_ok_cannot_be_given_by_a_click_that_was_already_on_its_way(window: Any) -> None:
    s = status()
    note = note_for(View(), s)
    window.show(note, pending(s))
    approve = buttons(window.top)[-1]
    approve.invoke()
    assert window.pressed == []
    window._seen -= 1
    window.show(note, pending(s))
    approve.invoke()
    approve.invoke()  # a double click is one answer
    assert window.pressed == [("approve", "a1")]


@pytest.mark.skipif(sys.platform != "win32", reason="messages of Windows")
def test_a_click_leaves_the_program_in_front_where_it_is(window: Any) -> None:
    """An approved step does not run when the window in front has changed."""
    import ctypes

    window.show(Note("Listening"))
    user32 = ctypes.WinDLL("user32")  # type: ignore[attr-defined, unused-ignore]
    asked = (ctypes.c_void_p(window.hwnd), 0x21, ctypes.c_void_p(window.hwnd), 0x2010001)
    assert user32.SendMessageW(*asked) == 3  # MA_NOACTIVATE


@pytest.mark.skipif(sys.platform != "win32", reason="messages of Windows")
def test_jarvis_cannot_press_its_own_ok(window: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """Whatever moves the mouse for JARVIS makes the note step aside first."""
    from jarvis_desktop import note_window

    hidden: list[int] = []
    monkeypatch.setattr(note_window._user32, "ShowWindow", lambda _hwnd, how: hidden.append(how))
    window.show(note_for(View(), status()), pending(status()))
    r = note_window.wintypes.RECT()
    note_window._user32.GetWindowRect(window.hwnd, note_window.ctypes.byref(r))
    window.let_through(r.left - 5, r.top + 5)
    assert hidden == []
    window.let_through(r.left + 5, r.top + 5)
    assert hidden == [0]


def test_the_pause_before_an_ok_counts_from_when_it_is_seen(window: Any) -> None:
    """A question that comes while the note is out of JARVIS's way shows up later."""
    s = status()
    note = note_for(View(), s)
    window._through_until = time.monotonic() + 60
    window.show(note, pending(s))
    window._since -= 5
    window._seen -= 5
    window.show(note, pending(s))
    window._through_until = time.monotonic() - 1  # now it comes back
    window.show(note, pending(s))
    window.show(note, pending(s))
    buttons(window.top)[-1].invoke()
    assert window.pressed == []
    window._seen -= 1
    window.show(note, pending(s))
    buttons(window.top)[-1].invoke()
    assert window.pressed == [("approve", "a1")]


def test_the_note_goes_away_by_itself(window: Any) -> None:
    note = Note("Working", heard="Hi", seconds=2.5)
    window.show(note)
    assert window._shown
    window._since -= 3
    window.show(note)
    assert not window._shown
    window.show(None)
    window.show(note)
    assert window._shown
