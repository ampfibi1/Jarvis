"""Every page of the window can be built and laid out, with invented data.

The window is never shown: it stays withdrawn, and nothing outside it is touched.
"""

from __future__ import annotations

import contextlib
import sys
import threading
import time
import tkinter as tk
from collections.abc import Iterator
from concurrent.futures import Future
from dataclasses import replace
from pathlib import Path
from tkinter import font as tkfont
from tkinter import ttk
from types import SimpleNamespace
from typing import Any

import pytest
from PIL import Image

from jarvis_desktop import gui, languages, water_ball
from jarvis_desktop import window_kit as kit
from jarvis_desktop.config import Settings
from jarvis_desktop.controller import Controller, Pairing
from jarvis_desktop.key_help import KEY_HELP
from jarvis_desktop.update import Update, UpdateError
from jarvis_desktop.water_ball import WaterBall


class _Agent:
    """Answers every call the window makes to the agent."""

    def __getattr__(self, _name: str) -> Any:
        return lambda *_a, **_k: (200, {"devices": []})


windows = pytest.mark.skipif(sys.platform != "win32", reason="Windows only")


SETTLE = gui.JarvisWindow.settle  # the window below does without


@pytest.fixture(scope="module")
def window(tmp_path_factory: pytest.TempPathFactory) -> Iterator[gui.JarvisWindow]:
    """One for all tests: Tk does not start twice reliably in one program."""
    with pytest.MonkeyPatch.context() as monkeypatch:
        yield from _window(tmp_path_factory.mktemp("window"), monkeypatch)


def _window(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[gui.JarvisWindow]:
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("no screen here")
    root.withdraw()
    saved: list[str] = []
    monkeypatch.setattr(Controller, "saved_services", lambda _s: saved)
    monkeypatch.setattr(Controller, "has_ai", lambda _s: bool(saved))
    monkeypatch.setattr(Controller, "find_local_ai", lambda _s: [])
    monkeypatch.setattr(
        Controller,
        "start_pairing",
        lambda _s: Pairing(
            "ABCD2345", time.monotonic() + 60, "https://relay.example/pair#c=A", True
        ),
    )
    for name in ("poll", "settle"):
        monkeypatch.setattr(gui.JarvisWindow, name, lambda *_a, **_k: None)
    c = Controller(Settings(data_dir=tmp_path, relay="https://relay.example"))
    c._client = _Agent()  # type: ignore[assignment]
    w = gui.JarvisWindow(root, c, None)
    w.devices_loaded, w.status_loaded = True, True
    w.status = {"state": "ready"}
    w.saved = saved  # type: ignore[attr-defined]
    yield w
    kit._pictures.clear()
    with contextlib.suppress(tk.TclError):  # a Mac may have cleared a command away already
        root.destroy()


@pytest.fixture(autouse=True)
def fresh(window: gui.JarvisWindow) -> None:
    window.saved.clear()  # type: ignore[attr-defined]
    window.devices, window.status = [], {"state": "ready"}
    window.tab, window._key_service, window._known_devices = "home", None, None
    window.tasks = []


def words(parent: tk.Misc) -> list[str]:
    """All text on a page, buttons included."""
    found: list[str] = []
    for w in parent.winfo_children():
        if "text" in (w.keys() or ()):
            found.append(str(w.cget("text")))
        found += words(w)
    return found


def test_the_window_starts_with_the_code_and_nothing_else(window: gui.JarvisWindow) -> None:
    window.render(force=True)
    shown = set(words(window.body))
    assert {"Scan this with your phone's camera", "New code"} <= shown
    assert not shown & {"Google Gemini", "AI key", "Phone", "Talking and AI"}


def paired(window: gui.JarvisWindow, *names: str) -> None:
    window.devices = [{"device_id": n, "name": n} for n in names or ("Pixel",)]
    window.render(force=True)


@pytest.mark.parametrize("tab", ["home", "devices", "ai", "settings"])
def test_menu_and_stop_are_on_every_page(window: gui.JarvisWindow, tab: gui.Tab) -> None:
    paired(window)
    window.go(tab)
    assert window.page == tab
    assert window.side.winfo_manager()
    assert {"Home", "Devices", "Talking and AI", "Settings", "STOP"} <= set(words(window.side))


def test_no_menu_before_the_first_phone(window: gui.JarvisWindow) -> None:
    window.render(force=True)
    assert not window.side.winfo_manager()


def test_home_shows_the_last_tasks(window: gui.JarvisWindow) -> None:
    paired(window)
    assert any("Nothing yet" in w for w in words(window.body))
    window.tasks = [
        {"task_id": "1", "instruction": "Open  the\ncalculator", "state": "completed"},
        {"task_id": "2", "instruction": "Send the report " * 20, "state": "failed"},
    ]
    window.update_dynamic()
    shown = words(window.body)
    assert {"Open the calculator", "Done", "Not finished"} <= set(shown)
    assert not any("Nothing yet" in w for w in shown)
    assert max(len(w) for w in shown) < 120


def test_ai_is_turned_on_from_the_dashboard(window: gui.JarvisWindow) -> None:
    window.devices = [{"device_id": "a", "name": "Pixel"}]
    window.render(force=True)
    assert {"Talking and AI", "Off", "Turn on"} <= set(words(window.body))

    window.open_ai()
    assert {"Google Gemini", "OpenRouter", "Set up"} <= set(words(window.body))
    window.choose_service("gemini")
    assert "Save key" in words(window.body)
    window.choose_service(gui.LOCAL)
    assert {"Search", "Use this model"} <= set(words(window.body))

    window.close_ai()
    assert window.page == "home"
    window.saved.append("gemini")  # type: ignore[attr-defined]
    window.render(force=True)
    assert {"Google Gemini", "Change"} <= set(words(window.body))


def test_the_ai_page_goes_back_to_the_code_without_a_phone(window: gui.JarvisWindow) -> None:
    window.open_ai()
    assert "Back" in words(window.body)
    window.open_ai("gemini")
    assert "Save key" in words(window.body)
    window.close_ai()
    assert "New code" in words(window.body)


def test_a_phone_opens_the_ai_page_although_the_window_is_hidden(
    window: gui.JarvisWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    window.devices = [{"device_id": "a", "name": "Pixel"}]
    window.render(force=True)
    shown: list[bool] = []
    monkeypatch.setattr(window, "show", lambda: shown.append(True))
    window._answer_ai_request()
    assert shown == [] and window.page == "home"
    window.ai_wanted.set()  # from the agent's thread
    window._answer_ai_request()
    assert shown == [True] and "Google Gemini" in words(window.body)
    # Somebody who is in the middle of it is not sent back to the start.
    window.choose_service("gemini")
    window.ai_wanted.set()
    window._answer_ai_request()
    assert "Save key" in words(window.body)


def test_only_another_device_is_announced(
    window: gui.JarvisWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[str] = []
    monkeypatch.setattr(kit, "ask", lambda _r, title, *_a, **_k: asked.append(title))
    first, second = {"device_id": "a", "name": "Pixel"}, {"device_id": "b", "name": "Tablet"}
    window._known_devices = set()
    window.on_devices([first])  # the setup: the live screen on the phone says it all
    assert asked == []
    window._known_devices = {"a"}
    window.on_devices([first, second])
    assert asked == ["Device paired"]


def test_every_control_has_its_place(window: gui.JarvisWindow) -> None:
    window.saved[:] = ["gemini"]  # type: ignore[attr-defined]
    paired(window, "Pixel", "Tablet")
    assert {"Pixel", "Tablet", "Google Gemini"} <= set(words(window.body))
    window.go("devices")
    assert {"Pixel", "Tablet", "Remove", "Show the QR code"} <= set(words(window.body))
    window.go("settings")
    assert {"Ask before every click", "Connection", "Quit"} <= set(words(window.body))


def test_resume_shows_only_while_stopped(window: gui.JarvisWindow) -> None:
    paired(window)
    assert not window.resume_btn.winfo_manager()
    window.status = {"state": "stopped"}
    window.update_dynamic()
    assert window.resume_btn.winfo_manager()
    window.status = {"state": "ready"}
    window.update_dynamic()
    assert not window.resume_btn.winfo_manager()


def test_a_new_device_gets_its_code_on_the_devices_page(window: gui.JarvisWindow) -> None:
    paired(window)
    window.go("devices")
    assert window.qr is None
    window.show_code()
    assert window.qr is not None and "New code" in words(window.body)
    window.go("home")
    window.go("devices")
    assert window.qr is None  # not again by itself


def test_the_switch_to_be_asked_before_every_click(window: gui.JarvisWindow) -> None:
    """It is saved, and it counts at once, also in a running task."""
    tasks = SimpleNamespace(click_approval="app")
    window.c.runtime = SimpleNamespace(link=None, state=SimpleNamespace(tasks=tasks))  # type: ignore[assignment]
    window.devices = [{"device_id": "a", "name": "Pixel 9"}]
    try:
        window.go("settings")
        assert "Ask before every click" in words(window.body)
        assert window.ask_each.get() is False
        window.ask_each.set(True)
        window.toggle_ask_each()
        assert tasks.click_approval == "always"
        saved = (window.c.settings.data_dir / "settings.env").read_text(encoding="utf-8")
        assert "JARVIS_AI_CLICK_APPROVAL=always" in saved
        window.render(force=True)
        assert window.ask_each.get() is True
        window.ask_each.set(False)
        window.toggle_ask_each()
        assert tasks.click_approval == window.c.settings.ai_click_approval == "app"
    finally:
        window.c.runtime = None


def _switches(window: gui.JarvisWindow, monkeypatch: pytest.MonkeyPatch, sure: bool) -> list[str]:
    asked: list[str] = []
    monkeypatch.setattr(
        window, "sure", lambda title, *_a: (asked.append(title), sure)[1], raising=False
    )
    return asked


def test_full_access_is_off_until_the_user_is_sure(
    window: gui.JarvisWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    paired(window)
    try:
        window.go("settings")
        assert window.full_on.get() is False and not window.c.settings.full_access
        asked = _switches(window, monkeypatch, sure=False)
        window.full_on.set(True)
        window.toggle_full_access()
        assert asked == ["Give JARVIS full access?"]
        assert window.full_on.get() is False and not window.c.settings.full_access

        _switches(window, monkeypatch, sure=True)
        window.toggle_full_access()
        assert window.full_on.get() is True and window.c.settings.full_access
        saved = (window.c.settings.data_dir / "settings.env").read_text(encoding="utf-8")
        assert "JARVIS_FULL_ACCESS=true" in saved
        window.go("home")
        sign = "Full access is on: JARVIS does what you say without asking."
        assert sign in words(window.body)

        asked = _switches(window, monkeypatch, sure=False)
        window.toggle_full_access()  # off needs no question
        assert not asked and not window.c.settings.full_access
        window.go("home")
        assert sign not in words(window.body)
    finally:
        window.c.set_full_access(False)


@windows
def test_handover_to_one_phone_and_back(
    window: gui.JarvisWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[str | None] = []
    monkeypatch.setattr(window.c, "hand_over", lambda d: (asked.append(d), True)[1], raising=False)
    monkeypatch.setattr(window, "in_background", lambda work, done: done(work()))
    monkeypatch.setattr(window, "poll_once", lambda *_a: None)
    paired(window, "Pixel 9")
    device = window.devices[0]["device_id"]
    window.press_handover()
    assert asked == [device]

    window.status = {"state": "ready", "handed_to": {"device_id": device, "name": "Pixel 9"}}
    window.render()  # the change alone draws the page again
    shown = words(window.body)
    assert "Take back" in shown and "Handover" not in shown and " Talk" not in shown
    assert "Only Pixel 9 uses JARVIS now. This PC does not listen." in shown
    window.take_back()
    assert asked == [device, None]

    window.status = {"state": "ready"}
    window.render()
    shown = words(window.body)
    assert "Handover" in shown and " Talk" in shown


def test_with_two_phones_the_user_chooses(window: gui.JarvisWindow) -> None:
    paired(window, "Pixel 9", "iPad")
    window.press_handover()
    assert window.page == "devices"
    assert words(window.body).count("Handover") == 2


def test_a_bad_answer_can_be_reported(
    window: gui.JarvisWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The Microsoft Store asks this of every app with an AI."""
    opened: list[str] = []
    monkeypatch.setattr(gui.package, "open_page", opened.append)
    paired(window)
    window.go("settings")
    window.report_btn.invoke()
    assert opened == [gui.REPORT_URL]


def test_the_water_ball_draws_and_ends_with_its_page(window: gui.JarvisWindow) -> None:
    ball = WaterBall(window.root, 40, lambda: {"state": "ready"})
    try:
        empty = ball._photo.get(20, 20)
        for _ in range(400):  # the first picture opens the graphics chip
            if ball._photo.get(20, 20) != empty:
                break
            ball.after_cancel(ball._job)
            if ball._picture is None:
                ball.seen = lambda: True  # type: ignore[method-assign]
            ball._frame()
            time.sleep(0.01)
        assert ball._photo.get(20, 20) != empty
    finally:
        ball.destroy()
    window.root.update()  # nothing is left that draws on it


def test_the_water_ball_goes_on_after_a_picture_that_failed(
    window: gui.JarvisWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    ball = WaterBall(window.root, 40, lambda: None)
    try:
        ball.after_cancel(ball._job)
        ball._picture = Future()
        ball._picture.set_exception(OSError("the graphics driver went away"))
        later: list[int] = []
        monkeypatch.setattr(ball, "after", lambda ms, _f: later.append(ms) or "after#0")
        ball._tick()
        assert later and later[0] >= 1000
    finally:
        monkeypatch.undo()
        ball.destroy()


@pytest.mark.parametrize(
    ("room", "shown"), [(20, "Google Gemini"), (13, "Google Gemini"), (8, "Google…"), (1, "…")]
)
def test_a_name_is_cut_with_an_ellipsis(room: int, shown: str) -> None:
    assert kit.shorten("Google Gemini", room, len) == shown


@pytest.mark.parametrize(
    ("state", "seen"),
    [("normal", True), ("zoomed", True), ("iconic", False), ("withdrawn", False)],
)
def test_the_water_ball_rests_while_the_window_is_away(
    window: gui.JarvisWindow, monkeypatch: pytest.MonkeyPatch, state: str, seen: bool
) -> None:
    ball = WaterBall(window.root, 40, lambda: None)
    monkeypatch.setattr(water_ball, "_moves", lambda: True)
    try:
        monkeypatch.setattr(ball, "winfo_viewable", lambda: True)  # also said when minimised
        monkeypatch.setattr(ball, "winfo_toplevel", lambda: SimpleNamespace(state=lambda: state))
        assert ball.seen() is seen
        ball.after_cancel(ball._job)
        ball._picture = Future()
        ball._picture.set_result(Image.new("RGBa", (4, 4)))
        ball._frame()  # shows the finished one; only a seen ball starts another
        assert (ball._picture is not None) is seen
    finally:
        monkeypatch.undo()
        ball.destroy()


class _Door:
    """Takes the place of the water between the ball and the window."""

    holds_ball = False

    def __init__(self) -> None:
        self.asked: list[str] = []

    def possible(self) -> bool:
        return True

    def open(self, _then: Any) -> None:
        self.asked.append("open")

    def close(self, _then: Any) -> None:
        self.asked.append("close")


def test_the_ball_opens_the_window_and_closing_brings_it_back(
    window: gui.JarvisWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    door = _Door()
    monkeypatch.setattr(window, "door", door)
    monkeypatch.setattr(window, "_hidden", True)
    monkeypatch.setattr(window.root, "state", lambda: "normal")
    monkeypatch.setattr(window.root, "winfo_viewable", lambda: True)
    window.show()
    assert door.asked == ["open"] and window.is_open
    window.hide()
    assert door.asked == ["open", "close"] and not window.is_open


def test_the_ball_is_at_the_top_whenever_the_window_is_not_it(
    window: gui.JarvisWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    state, front = "normal", True
    monkeypatch.setattr(window, "_hidden", False)
    monkeypatch.setattr(window.root, "state", lambda: state)
    monkeypatch.setattr(window, "in_front", lambda: front)
    assert window.ball_away("idle") and window.ball_away("working")
    front = False  # JARVIS works in another program: that must be seen
    assert window.ball_away("idle") and not window.ball_away("working")
    state = "iconic"
    assert not window.ball_away("idle")
    state = "normal"
    monkeypatch.setattr(window, "_hidden", True)
    assert not window.ball_away("idle")
    door = _Door()
    door.holds_ball = True
    monkeypatch.setattr(window, "door", door)
    assert window.ball_away("working")


# --- talking at this PC ------------------------------------------------------------------


@windows
def test_without_a_phone_the_pc_itself_is_enough(window: gui.JarvisWindow) -> None:
    window.render(force=True)
    assert window.page == "pair" and "Use this PC" in words(window.body)
    window.use_without_phone()
    assert window.page == "ai"
    window.saved.append("gemini")  # type: ignore[attr-defined]
    window.close_ai()
    assert window.page == "home"
    assert {" Talk", "No phone yet", "Connect"} <= set(words(window.body))
    assert window.side.winfo_manager()
    window.show_code()
    assert window.page == "devices" and window.qr is not None


@windows
def test_talk_needs_an_ai_first(window: gui.JarvisWindow, monkeypatch: pytest.MonkeyPatch) -> None:
    paired(window)
    started: list[str] = []
    monkeypatch.setattr(window.talk, "start", lambda: started.append("talk"))
    window.press_talk()
    assert window.page == "ai" and not started
    window.saved.append("gemini")  # type: ignore[attr-defined]
    window.go("home")
    window.press_talk()
    assert started == ["talk"]


@windows
def test_talking_can_be_switched_off(window: gui.JarvisWindow) -> None:
    try:
        paired(window)
        assert " Talk" in words(window.body)
        window.go("settings")
        assert "Say the answers aloud" in words(window.body)
        window.set_keys = lambda: None  # type: ignore[method-assign]
        window.toggle_pc_voice()
        assert not window.c.settings.pc_voice
        window.go("home")
        assert " Talk" not in words(window.body)
        window.toggle_speak()
        assert not window.c.settings.speak
    finally:
        window.c.set_pc_voice(True)
        window.c.set_speak(True)


@windows
def test_the_window_makes_room_when_talking_starts(
    window: gui.JarvisWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    did: list[str] = []
    monkeypatch.setattr(window.talk, "start", lambda: did.append("talk"))
    monkeypatch.setattr(window, "hide", lambda: did.append("hide"))
    monkeypatch.setattr(gui.JarvisWindow, "is_open", True)
    monkeypatch.setattr(window, "island", object())
    monkeypatch.setattr(window, "note", object())
    window.toggle_talk()
    assert did == ["talk", "hide"]


def test_the_buttons_of_the_note(window: gui.JarvisWindow, monkeypatch: pytest.MonkeyPatch) -> None:
    asks = {"approval_id": "a1", "task_id": "t1", "step_hash": "h"}
    status = {
        "active_task": {"task_id": "t1", "origin_device": "this PC"},
        "pending_approvals": [asks],
    }
    given: list[Any] = []
    monkeypatch.setattr(window.c, "live_status", lambda: status)
    monkeypatch.setattr(window.c, "answer_approval", lambda a, d: given.append((a, d)))
    monkeypatch.setattr(window, "in_background", lambda work, done: done(work()))
    window.answer_note("approve", "a0")  # that one is over
    assert given == []
    window.answer_note("approve_task", "a1")
    assert given == [(asks, "approve_task")]
    monkeypatch.setattr(window.c, "resume_task", lambda: given.append("on"))
    window.answer_note("continue", None)
    assert given[1:] == ["on"]
    window.answer_note("ai", None)
    assert window.page == "ai"


def test_two_quick_clicks_on_direct_end_where_the_switch_stands(
    window: gui.JarvisWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    before, running, calls = window.c.settings.direct, [0], []

    def set_direct(on: bool) -> None:
        running[0] += 1
        assert running[0] == 1  # never two at once: the first connection would run on
        time.sleep(0.1)
        window.c.settings = replace(window.c.settings, direct=on)
        calls.append(on)
        running[0] -= 1

    monkeypatch.setattr(window.c, "set_direct", set_direct)
    paired(window)
    window.go("settings")
    try:
        for _ in range(2):
            window.direct_on.set(not window.direct_on.get())
            window.toggle_direct()
        end = time.monotonic() + 1
        while time.monotonic() < end:
            window.root.update()
        assert window.c.settings.direct == window.direct_on.get() == before
    finally:
        window.c.settings = replace(window.c.settings, direct=before)


def test_another_thread_never_waits_for_the_window(window: gui.JarvisWindow) -> None:
    """Python tidies up in whichever thread runs; Tk makes any but the first one wait."""
    root = window.root
    holder: list[Any] = [
        tk.BooleanVar(root),
        tk.PhotoImage(master=root, width=1, height=1),
        tkfont.Font(root, size=9),
    ]
    name = str(holder[0])
    picture = str(holder[1])
    waited: list[float] = []

    def tidy() -> None:
        start = time.monotonic()
        holder.clear()
        waited.append(time.monotonic() - start)

    thread = threading.Thread(target=tidy)
    thread.start()
    thread.join()
    assert waited[0] < 0.5
    kit.tidy_up()
    assert not root.tk.getboolean(root.tk.call("info", "exists", name))
    assert picture not in root.image_names()


def test_a_switch_that_cannot_be_saved_goes_back(
    window: gui.JarvisWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(*_a: Any) -> None:
        raise OSError(28, "No space left on device")

    said: list[str] = []
    monkeypatch.setattr("jarvis_desktop.controller.write_setting", full)
    monkeypatch.setattr(kit, "ask", lambda _root, _title, text, *_a: said.append(text))
    paired(window)
    window.go("settings")
    before = window.ask_each.get()
    switch = next(w for w in _all(window.body) if str(w).endswith("checkbutton"))
    switch.invoke()  # type: ignore[attr-defined]
    window.root.update()
    assert window.ask_each.get() == before
    assert len(said) == 1


@pytest.mark.parametrize("answer", [False, OSError("no answer")])
def test_what_did_not_work_is_said(
    window: gui.JarvisWindow, monkeypatch: pytest.MonkeyPatch, answer: Any
) -> None:
    said: list[str] = []
    monkeypatch.setattr(kit, "ask", lambda _root, title, *_a: said.append(title))
    monkeypatch.setattr(window, "sure", lambda *_a: True)
    monkeypatch.setattr(window, "in_background", lambda _work, done: done(answer))
    monkeypatch.setattr(window, "poll_once", lambda *_a: None)
    window.stop()
    window.revoke("d1", "Pixel")
    assert said == ["JARVIS could not be stopped", "Pixel was not removed"]
    answer = True
    window.stop()
    window.revoke("d1", "Pixel")
    assert len(said) == 2


def test_a_key_being_checked_leaves_the_next_one_alone(
    window: gui.JarvisWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    checks: list[Any] = []
    monkeypatch.setattr(window, "in_background", lambda _work, done: checks.append(done))
    first, second = list(KEY_HELP)[:2]
    window.open_ai(first)
    window.key_entry.insert(0, "first")
    window.save_key()
    window.choose_service(second)
    window.key_entry.insert(0, "second")
    window.save_key()  # one at a time, but not without a word
    assert "Still checking" in str(window.key_msg.cget("text"))
    checks[0](None)
    assert window.key_entry.get() == "second"
    window.save_key()
    assert len(checks) == 2
    checks[1](None)


@pytest.mark.parametrize("service", list(KEY_HELP))
def test_the_page_of_every_ai(
    window: gui.JarvisWindow, monkeypatch: pytest.MonkeyPatch, service: str
) -> None:
    saved: list[tuple[Any, ...]] = []
    monkeypatch.setattr(window, "in_background", lambda work, done: done(work()))
    monkeypatch.setattr(window.c, "save_api_key", lambda *a: saved.append(a) or "no")
    monkeypatch.setattr(window.c, "save_other_ai", lambda *a: saved.append(a) or "no")
    monkeypatch.setattr(window.c, "other_models", lambda *_a: ["sees", "blind"])
    window.open_ai(service)
    window.key_entry.insert(0, "a key")
    if service == "other":
        window.address_box.set("https://api.example.com/v1")
        window.search_models()
        assert window.model_box.get() == "sees"
        window.save_other()
        assert saved == [("https://api.example.com/v1", "a key", "sees")]
    else:
        window.save_key()
        models = KEY_HELP[service].models
        assert saved == [("a key", service, models[0][0] if models else None)]
    assert "no" in str(window.key_msg.cget("text"))


def test_one_error_does_not_end_what_repeats(
    window: gui.JarvisWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Else the keys for talking are dead, or the window stands still, until a restart."""

    def broken(*_a: Any, **_k: Any) -> None:
        raise tk.TclError("no more pictures")

    later: list[int] = []
    monkeypatch.setattr(window.root, "after", lambda ms, *_a: later.append(ms))
    for name in ("update_note", "show", "_answer_ai_request", "render"):
        monkeypatch.setattr(window, name, broken)
    monkeypatch.setattr(window, "in_background", lambda work, done: done(work()))
    window.follow_talk()
    window.watch_show_requests(lambda: True)
    window.watch_ai_requests()
    assert later == [100, 400, 400]
    window.poll_once(lambda: later.append(2000))
    assert later[-1] == 2000


def _all(parent: tk.Misc) -> Iterator[tk.Misc]:
    for w in parent.winfo_children():
        yield w
        yield from _all(w)


@pytest.fixture
def back_to_english(window: gui.JarvisWindow) -> Iterator[None]:
    yield
    window.use_language("")


@pytest.mark.usefixtures("back_to_english")
@pytest.mark.parametrize("tag", ["es", "ar", "hi"])
def test_the_whole_window_changes_its_language(window: gui.JarvisWindow, tag: str) -> None:
    paired(window)
    names = {"JARVIS", "Ctrl", "Alt", "Shift", "S", "J"}
    pages: tuple[gui.Tab, ...] = ("home", "devices", "ai", "settings")

    def everything() -> set[str]:
        found: set[str] = set()
        for page in pages:
            window.go(page)
            found |= {w.strip("\u202b") for w in (*words(window.body), *words(window.side))}
        return {w for w in found if w and w not in names}

    before = everything()
    window.use_language(tag)
    after = everything()
    assert {w for w in before & after if w in languages.table()} == set()
    assert window.c.settings.language == tag


@pytest.mark.usefixtures("back_to_english")
def test_in_arabic_the_menu_is_on_the_right(window: gui.JarvisWindow) -> None:
    paired(window)
    window.go("settings")
    assert window.side.pack_info()["side"] == "left"
    window.use_language("ar")
    assert window.side.pack_info()["side"] == "right"
    window.use_language("hi")
    assert window.side.pack_info()["side"] == "left"


@pytest.mark.usefixtures("back_to_english")
def test_the_first_page_has_the_language_too(window: gui.JarvisWindow) -> None:
    window.render(force=True)

    def boxes(parent: tk.Misc) -> list[ttk.Combobox]:
        found = [w for w in parent.winfo_children() if isinstance(w, ttk.Combobox)]
        return found + [b for w in parent.winfo_children() for b in boxes(w)]

    (box,) = boxes(window.body)
    assert box["values"] == ("Automatic", "English", "Español", "العربية", "हिन्दी")
    window.use_language("es")
    assert "Código nuevo" in words(window.body)
    assert boxes(window.body)[0].get() == "Español"


def test_arabic_reads_from_the_right_in_every_line(window: gui.JarvisWindow) -> None:
    text = "افتح JARVIS الآن من هاتفك"
    lines = kit.lines_from_right(text, 12, len).split("\n")
    assert [line[0] for line in lines] == ["\u202b"] * 3
    assert [line[1:] for line in lines] == ["افتح JARVIS", "الآن من", "هاتفك"]
    # Tk cuts a line after 200 bytes and would put the end first.
    long = kit.lines_from_right(" ".join(["كلمة"] * 90), 0, len)
    assert max(len(line.encode()) for line in long.split("\n")) <= 200
    assert long.replace("\n\u202b", " ") == "\u202b" + " ".join(["كلمة"] * 90)

    # An answer in Arabic, while the window is in English.
    label = ttk.Label(window.root, text="Ready", style="Card.Muted.TLabel")
    label.config(text=text)
    assert label.cget("text") == f"\u202b{text}"
    assert kit._WITH_ARABIC[0] in str(label.cget("font"))
    label.config(text="Ready")
    assert (label.cget("text"), str(label.cget("font"))) == ("Ready", "")
    label.destroy()


# --- when something of this PC is in the way ---------------------------------------------


def test_without_internet_the_first_page_says_so_and_offers_the_wifi(
    window: gui.JarvisWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    link = SimpleNamespace(online=False, relay="https://relay.example")
    monkeypatch.setattr(window.c, "runtime", SimpleNamespace(link=link))
    asked: list[bool] = []
    monkeypatch.setattr(window.c, "set_direct", asked.append)
    monkeypatch.setattr(window, "in_background", lambda work, done: done(work()))
    monkeypatch.setattr(window, "_offline_since", None)
    window.render(force=True)
    assert window.qr is not None and "Connecting…" in words(window.body)
    offer = "Use the same Wi-Fi instead"
    assert offer not in words(window.body)
    monkeypatch.setattr(window, "_offline_since", time.monotonic() - gui.OFFLINE_S - 1)
    window.pair()
    assert offer in words(window.body)
    assert any("Check the internet" in w for w in words(window.body))
    window.use_same_wifi()
    assert asked == [True] and not window.qr.way_out.winfo_manager()
    link.online = True  # over the Wi-Fi: only the app can use this code
    code = Pairing("ABCD2345", time.monotonic() + 60, "https://relay.example/pair#c=A", False)
    monkeypatch.setattr(window.c, "start_pairing", lambda: code)
    window.pair()
    assert "Install the JARVIS app on your phone" in words(window.body)


def test_something_stays_on_the_screen_when_windows_refuses_the_ball(
    window: gui.JarvisWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    done: list[str] = []
    monkeypatch.setattr(window.root, "iconify", lambda: done.append("taskbar"))
    ball = SimpleNamespace(works=True)
    monkeypatch.setattr(window, "island", ball)
    monkeypatch.setattr(window, "_hidden", True)
    SETTLE(window)
    assert not done
    ball.works = False
    SETTLE(window)
    SETTLE(window)
    assert done == ["taskbar"] and not window._hidden


@windows
def test_the_window_its_questions_and_its_lists_have_round_corners(
    window: gui.JarvisWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: dict[str, dict[int, int]] = {}
    monkeypatch.setattr(kit, "_frame", lambda w, looks: asked.setdefault(w, {}).update(looks))
    kit.dark_frame(window.root, kit.CHROME)
    assert asked[window.root.wm_frame()][kit._CORNERS] == kit._ROUND
    asked.clear()
    box = kit.choice(window.root, ("One", "Two"), 0, lambda _n: None)
    window.root.tk.call(box.cget("postcommand"))
    window.root.tk.call("event", "generate", kit._list_of(box), "<Map>")
    assert [looks[kit._CORNERS] for looks in asked.values()] == [kit._ROUND_SMALL]
    box.destroy()


@windows
def test_a_window_over_the_whole_screen_and_windows_10_stay_square(
    window: gui.JarvisWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    build = SimpleNamespace(build=22000)
    monkeypatch.setattr(kit.sys, "getwindowsversion", lambda: build)
    state = ["normal"]
    monkeypatch.setattr(window.root, "state", lambda: state[0])
    assert kit.corner(window.root) == kit.px(8)
    state[0] = "zoomed"
    assert kit.corner(window.root) == 0
    state[0], build.build = "normal", 19045
    assert kit.corner(window.root) == 0


def test_a_new_version_shows_an_update_button(
    window: gui.JarvisWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    window.update_dynamic()
    assert not window.update_btn.winfo_manager()
    monkeypatch.setattr(window.updates, "how", "installed")
    monkeypatch.setattr(window.updates, "found", Update("9.0.0", small=False))
    installed: list[bool] = []
    monkeypatch.setattr(window.updates, "install", lambda: installed.append(True))
    monkeypatch.setattr(window, "in_background", lambda work, done: done(work()))
    window.update_dynamic()
    assert window.update_btn.winfo_manager() == "pack"
    assert window.update_btn.cget("text") == "Update to 9.0.0"
    answers = [False, True]
    monkeypatch.setattr(window, "sure", lambda *_a: answers.pop(0))
    window.update_jarvis()
    assert not installed  # asked first
    window.update_jarvis()
    assert installed == [True] and window.update_btn.instate(["disabled"])

    def fails() -> None:
        raise UpdateError("The update was not installed.")

    opened: list[str] = []
    monkeypatch.setattr(window.updates, "install", fails)
    monkeypatch.setattr(gui.package, "open_page", opened.append)
    monkeypatch.setattr(window, "sure", lambda *_a: True)
    window.update_jarvis()
    assert opened == [gui.RELEASES_URL]
    monkeypatch.setattr(window.updates, "how", "portable")
    monkeypatch.setattr(window.updates, "install", lambda: installed.append(False))
    window.update_jarvis()
    assert len(opened) == 2 and installed == [True]
    monkeypatch.setattr(window.updates, "found", None)
    window.update_dynamic()
    assert not window.update_btn.winfo_manager()


def test_small_updates_can_be_switched_off(
    window: gui.JarvisWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(window.updates, "how", "installed")
    monkeypatch.setattr(window, "devices", [{"device_id": "a", "name": "My phone"}])
    window.go("settings")
    assert window.auto_update_on.get()
    window.toggle_auto_update()
    assert not window.c.settings.auto_update
    assert "JARVIS_AUTO_UPDATE=false" in (window.c.settings.data_dir / "settings.env").read_text(
        encoding="utf-8"
    )
    window.toggle_auto_update()
