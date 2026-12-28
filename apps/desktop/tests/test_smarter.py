"""Clicking controls by name, Start-menu apps, memory, follow-ups and proof of "done"."""

from __future__ import annotations

import json
import re
import threading
import time
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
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

from jarvis_desktop import runtime
from jarvis_desktop.ai.models import AgentDecision
from jarvis_desktop.security.catalog import build_catalog
from jarvis_desktop.storage.database import Database
from jarvis_desktop.storage.memory import MAX_MEMORIES, MemoryFullError, MemoryStore
from jarvis_desktop.tools.com_worker import ComBusyError, ComWorker
from jarvis_desktop.tools.desktop import Rect, UiElement
from jarvis_desktop.tools.uia import document_text


def button(ref: int, name: str, x: int = 0, **kw: Any) -> UiElement:
    return UiElement(ref, "button", name, Rect(200 + x, 200, 240 + x, 220), **kw)


@pytest.fixture
def window(adapter, ai_state) -> int:  # noqa: F811
    ai_state.tasks.click_approval = "risky"
    win = adapter.add_window("calc.exe", "Calculator")
    adapter.foreground = win.hwnd
    adapter.elements[win.hwnd] = [button(1, "One"), button(2, "Equals", 50)]
    return int(win.hwnd)


def clicks(adapter) -> list[tuple[int, int]]:
    return [c[1][:2] for c in adapter.calls if c[0] == "mouse_click"]


def approve(c, status) -> None:
    a = status["pending_approvals"][0]
    r = cmd(
        c,
        "approval.respond",
        {
            "approval_id": a["approval_id"],
            "decision": "approve",
            "step_hash": a["step_hash"],
        },
    )
    assert r.status_code == 200, r.json()


# --- controls by name -------------------------------------------------------


def test_model_sees_controls_and_clicks_by_number(ai, provider, adapter, window) -> None:  # noqa: F811
    provider.decisions = [act("click_sequence", '{"elements": [1, 2, 1]}'), done()]
    submit(ai)
    wait_until(ai, task_state("completed"))
    assert '1 button \\"One\\"' in provider.prompts[0]
    assert clicks(adapter) == [(220, 210), (270, 210), (220, 210)]


def test_click_follows_a_control_that_moved(ai, provider, adapter, window) -> None:  # noqa: F811
    def move(_: str) -> AgentDecision:
        adapter.elements[window] = [button(9, "One", 300)]
        return act("click_element", '{"element": 1}')

    provider.decisions = [move, done()]
    submit(ai)
    wait_until(ai, task_state("completed"))
    assert clicks(adapter) == [(520, 210)]


@pytest.mark.parametrize(
    "after",
    [
        [],  # gone
        [button(1, "One", enabled=False)],
        [button(1, "One"), button(2, "One", 50)],  # a second one appeared elsewhere ...
    ],
)
def test_never_clicks_a_doubtful_control(ai, provider, adapter, window, after) -> None:  # noqa: F811
    def change(_: str) -> AgentDecision:
        adapter.elements[window] = [replace(e, rect=Rect(5, 5, 9, 9)) for e in after]
        return act("click_element", '{"element": 1}')

    provider.decisions = [change, AgentDecision(status="cannot_do", summary="no")]
    submit(ai)
    wait_until(ai, task_state("failed"))
    assert clicks(adapter) == []


def test_no_click_when_another_window_came_to_the_front(ai, provider, adapter, window) -> None:  # noqa: F811
    def popup(_: str) -> AgentDecision:
        adapter.foreground = adapter.add_window("other.exe", "Popup").hwnd
        return act("click_element", '{"element": 1}')

    provider.decisions = [popup, AgentDecision(status="cannot_do", summary="no")]
    submit(ai)
    s = wait_until(ai, task_state("failed"))
    assert s["active_task"]["steps"][0]["error_code"] == "FOCUS_MISMATCH"
    assert clicks(adapter) == []


def test_risk_is_judged_by_the_real_name_not_the_models_words(
    ai,  # noqa: F811
    provider,  # noqa: F811
    adapter,
    window,
) -> None:
    adapter.elements[window] = [button(1, "Delete account")]
    provider.decisions = [act("click_element", '{"element": 1}', "Click the harmless button")]
    submit(ai)
    s = wait_until(ai, task_state("awaiting_approval"))
    assert "Delete account" in s["pending_approvals"][0]["reason"]
    assert s["pending_approvals"][0]["preview"] is not None
    assert clicks(adapter) == []


def test_default_setting_asks_once_for_a_whole_sequence(
    ai,  # noqa: F811
    ai_state,  # noqa: F811
    provider,  # noqa: F811
    adapter,
    window,
) -> None:
    ai_state.tasks.click_approval = "always"
    provider.decisions = [act("click_sequence", '{"elements": [1, 2]}'), done()]
    submit(ai)
    s = wait_until(ai, task_state("awaiting_approval"))
    assert 'button "One", button "Equals"' in s["pending_approvals"][0]["reason"]
    assert clicks(adapter) == []
    approve(ai, s)
    wait_until(ai, task_state("completed"))
    assert len(clicks(adapter)) == 2


def test_screen_text_is_not_sent_when_screenshots_are_off(
    ai,  # noqa: F811
    ai_state,  # noqa: F811
    provider,  # noqa: F811
    window,
) -> None:
    ai_state.tasks.send_screenshot = False
    provider.decisions = [done()]
    submit(ai)
    wait_until(ai, task_state("completed"))
    assert '\\"One\\"' not in provider.prompts[0] and 'ui_elements":' not in provider.prompts[0]


# --- apps -------------------------------------------------------------------


def test_catalog_leaves_out_terminals_and_non_programs() -> None:
    found = [
        ("Spotify", "Spotify.App!x", ""),
        ("Command Prompt", r"{X}\cmd.exe", ""),
        ("Friendly Tool", "Auto.1", r"C:\Windows\System32\cmd.exe"),  # the name lies
        ("Git Bash", "Auto.2", r"C:\Program Files\Git\git-bash.exe"),
        ("Uninstall Foo", "Auto.3", r"C:\Foo\unins000.exe"),
        ("Foo Guide", "Auto.4", r"C:\Foo\guide.chm"),
        ("Foo Home", "https://foo.example", ""),
        ('Bad"Id', 'x" --flag', ""),
        ("7-Zip File Manager", "Auto.5", r"C:\Program Files\7-Zip\7zFM.exe"),
    ]
    assert set(build_catalog(found)) == {"spotify", "app-7-zip-file-manager"}


def test_start_menu_app_needs_approval_once(ai, provider, adapter, ctx) -> None:  # noqa: F811
    ctx.catalog = build_catalog([("Spotify", "Spotify.App!x", "")])
    adapter.launch_creates["Spotify.App!x"] = "spotify.exe"
    provider.decisions = [act("open_application", '{"app": "spotify"}'), done()]
    submit(ai)
    s = wait_until(ai, task_state("awaiting_approval"))
    assert '"Spotify"' in s["pending_approvals"][0]["reason"]
    assert not any(c[0] == "launch_app" for c in adapter.calls)
    approve(ai, s)
    wait_until(ai, task_state("completed"))
    assert ("launch_app", "Spotify.App!x") in adapter.calls
    # The launch id stays on the PC; the model only sees the short name.
    assert "Spotify.App!x" not in provider.prompts[0] and "spotify" in provider.prompts[0]
    provider.decisions = [act("open_application", '{"app": "spotify"}'), done()]
    submit(ai)
    wait_until(ai, task_state("completed"))


def test_an_app_that_is_in_front_already_is_not_waited_for(invoke, adapter, ctx) -> None:
    """On a Mac opening it again brings no second window."""
    ctx.catalog = build_catalog([("Notes", "/Applications/Notes.app", "")])
    ctx.launch_wait_s = 20
    inside = "/Applications/Notes.app/Contents/MacOS/Notes"
    adapter.foreground = adapter.add_window("notes", "Shopping", image_path=inside).hwnd
    before = time.monotonic()
    payload = invoke("open_application", {"app": "notes"}).json()["payload"]
    assert payload["result"]["focused"]["title"] == "Shopping"
    assert time.monotonic() - before < 10


def test_switch_window_refuses_to_guess(invoke, adapter) -> None:
    adapter.add_window("a.exe", "Report 1 - Word")
    target = adapter.add_window("b.exe", "Report 2 - Word")
    r = invoke("switch_window", {"title": "report"})
    assert r.json()["payload"]["code"] == "TOOL_FAILED"
    assert invoke("switch_window", {"title": "report 2"}).status_code == 200
    assert adapter.foreground == target.hwnd


# --- memory -----------------------------------------------------------------


@pytest.fixture
def memory(ctx) -> MemoryStore:
    ctx.memory = MemoryStore(Database(None))
    return ctx.memory


def test_facts_are_saved_only_after_approval_and_used_later(
    ai,  # noqa: F811
    provider,  # noqa: F811
    memory,
) -> None:
    provider.decisions = [act("remember", '{"fact": "My editor is Notepad"}'), done()]
    submit(ai, "remember that my editor is Notepad")
    s = wait_until(ai, task_state("awaiting_approval"))
    assert memory.all() == []
    approve(ai, s)
    wait_until(ai, task_state("completed"))
    provider.decisions = [done()]
    submit(ai, "open my editor")
    wait_until(ai, task_state("completed"))
    assert "My editor is Notepad" in provider.prompts[-2]


@pytest.mark.parametrize(
    ("text", "fact"),
    [
        ("Remember that my lucky number is 408", "my lucky number is 408"),
        ("মনে রাখো আমার নাম রহিম", "আমার নাম রহিম"),
        ("mone rakho je amar boss Karim", "amar boss Karim"),
    ],
)
def test_claimed_memory_is_really_saved(ai, provider, memory, text, fact) -> None:  # noqa: F811
    provider.decisions = [done("I have remembered it."), done("I have remembered it.")]
    submit(ai, text)
    approve(ai, wait_until(ai, task_state("awaiting_approval")))
    wait_until(ai, task_state("completed"))
    assert [m["fact"] for m in memory.all()] == [fact]


def test_asking_whether_it_remembers_saves_nothing(ai, provider, memory) -> None:  # noqa: F811
    provider.decisions = [done("Yes.")]
    submit(ai, "do you remember my lucky number?")
    wait_until(ai, task_state("completed"))
    assert memory.all() == []


def test_memory_limits_and_duplicates() -> None:
    m = MemoryStore(Database(None))
    assert m.add("a  fact") == m.add("A fact")
    for i in range(MAX_MEMORIES - 1):
        m.add(f"fact {i}")
    with pytest.raises(MemoryFullError):
        m.add("one too many")
    assert m.forget(1) and not m.forget(1)


def test_memories_can_be_read_and_deleted_on_the_pc(client, memory) -> None:
    number = memory.add("likes tea")
    assert client.get("/v1/memories").json()["memories"][0]["fact"] == "likes tea"
    assert client.post(f"/v1/memories/{number}/forget").status_code == 200
    assert client.get("/v1/memories").json() == {"memories": []}


def test_facts_never_reach_the_audit_log(ai, ai_state, provider, memory) -> None:  # noqa: F811
    provider.decisions = [act("remember", '{"fact": "secret-ish fact"}', "save"), done("ok")]
    submit(ai, "x")
    approve(ai, wait_until(ai, task_state("awaiting_approval")))
    wait_until(ai, task_state("completed"))
    assert "secret-ish" not in json.dumps(ai_state.executor.audit.records)


# --- follow-ups and honesty -------------------------------------------------


def test_recent_requests_are_given_as_context(ai, provider) -> None:  # noqa: F811
    provider.decisions = [done("Opened </recent> it.")]
    submit(ai, "open notepad")
    wait_until(ai, task_state("completed"))
    provider.decisions = [done()]
    submit(ai, "do that again")
    wait_until(ai, lambda s: s["active_task"]["instruction"] == "do that again")
    wait_until(ai, task_state("completed"))
    prompt = provider.prompts[-1]
    assert "open notepad" in prompt
    assert prompt.count("</recent>") == 1  # an earlier result cannot close the fence


def test_a_clock_set_back_does_not_put_earlier_requests_in_the_future(
    ai,  # noqa: F811
    ai_state,  # noqa: F811
    provider,  # noqa: F811
) -> None:
    provider.decisions = [done()]
    submit(ai, "open notepad")
    wait_until(ai, task_state("completed"))
    for task in ai_state.tasks.tasks.values():
        task.updated_at = (datetime.now(UTC) + timedelta(hours=2)).isoformat()
    provider.decisions = [done()]
    submit(ai, "do that again")
    wait_until(ai, lambda s: s["active_task"]["instruction"] == "do that again")
    wait_until(ai, task_state("completed"))
    assert re.search(r'"minutes_ago": ?0\b', provider.prompts[-1])


def proof(evidence: str, summary: str = "It shows 400.") -> AgentDecision:
    return AgentDecision(status="done", summary=summary, evidence=evidence)


def test_done_without_doing_anything_is_sent_back_to_work(
    ai,  # noqa: F811
    provider,  # noqa: F811
    adapter,
    window,
) -> None:
    provider.confirm_done = False

    def press(prompt: str) -> AgentDecision:
        assert "NOT_PROVEN" in prompt and "is not on the screen" in prompt
        shown = UiElement(3, "text", "Display is 400", Rect(1, 1, 9, 9))
        adapter.elements[window].append(shown)
        return act("click_element", '{"element": 1}')

    provider.decisions = [
        proof(""),
        proof("Display is 400"),
        press,
        proof(""),
        proof('3 text "Display is 400"'),
    ]
    submit(ai)
    s = wait_until(ai, task_state("completed"))
    assert len(clicks(adapter)) == 1 and s["active_task"]["message"] == "It shows 400."


def test_admits_it_when_the_result_cannot_be_confirmed(ai, provider, window) -> None:  # noqa: F811
    provider.confirm_done = False
    provider.decisions = [proof("Display is 400") for _ in range(8)]
    submit(ai)
    s = wait_until(ai, task_state("failed"))
    assert "could not confirm" in s["active_task"]["message"]


def test_element_numbers_are_not_accepted_as_proof(ai, provider, adapter, window) -> None:  # noqa: F811
    provider.confirm_done = False
    adapter.elements[window] = [button(400, "One")]
    provider.decisions = [proof("400") for _ in range(8)]
    submit(ai)
    wait_until(ai, task_state("failed"))


# --- the Windows helper thread ----------------------------------------------


def test_hung_program_does_not_block_or_pile_up() -> None:
    worker, release = ComWorker(), threading.Event()
    assert worker.call(lambda: 42, 1) == 42
    with pytest.raises(TimeoutError):
        worker.call(lambda: release.wait(5), 0.05)
    with pytest.raises(ComBusyError):
        worker.call(lambda: 1, 0.05)
    release.set()


# --- text boxes and quotes ---------------------------------------------------


def text_box(ref: int, name: str, value: str = "", y: int = 0) -> UiElement:
    return UiElement(ref, "edit", name, Rect(200, 200 + y, 400, 220 + y), value=value)


def test_type_into_clicks_the_box_and_reads_it_back(ai, provider, adapter, window) -> None:  # noqa: F811
    adapter.elements[window] = [text_box(1, "Name"), text_box(2, "Phone", "123", 40)]
    provider.decisions = [
        act("type_into", '{"element": 2, "text": "5550142", "replace": true}'),
        done(),
    ]
    submit(ai)
    s = wait_until(ai, task_state("completed"))
    did = [c for c in adapter.calls if c[0] in ("mouse_click", "press_keys", "type_text")]
    assert [c[0] for c in did] == ["mouse_click", "press_keys", "type_text"]
    assert did[0][1][:2] == (300, 250) and did[1][1] == ("ctrl", "a") and did[2][1] == "5550142"
    assert "box_now_contains" in provider.prompts[-1]
    assert "5550142" not in json.dumps(s["active_task"]["steps"])  # typed text stays private


def test_type_into_waits_for_the_last_letters(ai, provider, adapter, window) -> None:  # noqa: F811
    """A slow program shows typed text bit by bit. Half of it looks like a mistake to the AI."""
    looks = 0

    def elements(_hwnd: int) -> list[UiElement]:
        nonlocal looks
        typed = any(c[0] == "type_text" for c in adapter.calls)
        looks += typed
        value = "" if not typed else "Second" if looks < 3 else "Second text"
        return [text_box(1, "Name", value)]

    adapter.elements[window] = elements(window)
    adapter.ui_elements = elements
    provider.decisions = [act("type_into", '{"element": 1, "text": "Second text"}'), done()]
    submit(ai)
    wait_until(ai, task_state("completed"))
    told = provider.prompts[-1].split("box_now_contains", 1)[1][:40]
    assert "Second text" in told, told


def test_type_into_refuses_a_button(ai, provider, adapter, window) -> None:  # noqa: F811
    provider.decisions = [
        act("type_into", '{"element": 1, "text": "x"}'),
        AgentDecision(status="cannot_do", summary="no"),
    ]
    submit(ai)
    wait_until(ai, task_state("failed"))
    assert not any(c[0] in ("mouse_click", "type_text") for c in adapter.calls)


def test_apps_installed_anywhere_can_be_typed_into_but_not_impostors(invoke, adapter) -> None:
    ours = adapter.add_window("spotify.exe", "Spotify", image_path=r"D:\Apps\Spotify.exe")
    adapter.foreground = ours.hwnd
    args = {"text": "x", "expected_process": "spotify.exe"}
    assert invoke("keyboard_type", args).status_code == 200
    fake = adapter.add_window("notepad.exe", "Notepad", image_path=r"D:\Downloads\notepad.exe")
    adapter.foreground = fake.hwnd
    r = invoke("keyboard_type", {"text": "x", "expected_process": "notepad.exe"})
    assert r.json()["payload"]["code"] == "FOCUS_MISMATCH"


@pytest.mark.parametrize(
    ("quote", "accepted"),
    [
        ("Total due: 4,250 BDT, Due date: 12 January", True),
        ('1 text "Total due: 4,250 BDT"; 2 text "Due date: 12 January"', True),
        ("Total due: 4,250 BDT, Paid in full", False),
    ],
)
def test_every_quoted_line_must_be_there(ai, provider, adapter, window, quote, accepted) -> None:  # noqa: F811
    provider.confirm_done = False
    adapter.elements[window] = [
        UiElement(1, "text", "Total due: 4,250 BDT", Rect(1, 1, 9, 9)),
        UiElement(2, "text", "Due date: 12 January", Rect(1, 20, 9, 29)),
    ]
    provider.decisions = [proof(quote) for _ in range(8)]
    submit(ai)
    wait_until(ai, task_state("completed" if accepted else "failed"))


def test_a_long_page_with_much_empty_space_is_read_to_the_end() -> None:
    page = "word     \n\n\n\n" * 4000
    asked: list[int] = []

    def get(limit: int) -> str:
        asked.append(limit)
        return page[:limit]

    text = document_text(get, 6001)
    assert len(text) >= 6001 and text.startswith("word\nword")
    assert len(asked) < 6
    assert document_text(lambda n: "short"[:n], 6001) == "short"
    assert document_text(lambda n: " " * n, 100) == ""  # and it comes to an end


def test_apps_with_names_in_other_scripts_can_be_opened() -> None:
    windows = r"C:\Windows\System32"
    found = [
        ("微信", "Auto.1", r"C:\Program Files\Tencent\WeChat\WeChat.exe"),
        ("الحاسبة", "Microsoft.WindowsCalculator_8wekyb3d8bbwe!App", ""),
        ("Яндекс Музыка", "ru.yandex.desktop.music", r"C:\Apps\YandexMusic.exe"),
        ("腾讯QQ", "Auto.2", r"C:\Tencent\QQNT\QQ.exe"),
        # The words that say what these are cannot be read, so look at the program.
        ("终端", "Microsoft.WindowsTerminal_8wekyb3d8bbwe!App", ""),
        ("命令提示符", r"{X}\cmd.exe", ""),
        ("服务", r"{X}\services.msc", rf"{windows}\services.msc"),
        ("注册表编辑器", "Auto.3", r"C:\Windows\regedit.exe"),
        ("磁盘清理", "Auto.4", rf"{windows}\cleanmgr.exe"),
        ("控制面板", "Microsoft.Windows.ControlPanel", ""),
        ("Удалить Foo", "Auto.5", r"C:\Foo\unins000.exe"),
        ("Удалить", "Auto.6", r"C:\Foo\uninstall.exe"),
        ("Foo deinstallieren", "Auto.7", r"C:\Foo\unins000.exe"),
    ]
    apps = build_catalog(found)
    assert set(apps) == {"wechat", "calculator", "yandexmusic", "qq"}
    assert apps["wechat"].name == "微信"


_SETTINGS = "windows.immersivecontrolpanel_cw5n1h2txyewy!microsoft.windows.immersivecontrolpanel"


@pytest.mark.parametrize(
    ("name", "launch_id", "app_id"),
    [
        ("微信 WeChat", "Tencent.WeChat", "wechat"),  # a Latin word in the name is enough
        ("Google Chrome 浏览器", "Chrome", "google-chrome"),
        ("Settings", _SETTINGS, "settings"),
        ("设置", _SETTINGS, "settings"),
        ("微信", r"{6D809377-6AF0-444B-8957-A3773F02200E}\Tencent\WeChat.exe", "wechat"),
        ("磁盘清理", r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\cleanmgr.exe", None),
        ("微信", "Tencent", None),  # nothing tells what it is
    ],
)
def test_the_id_of_an_app_in_another_script(name: str, launch_id: str, app_id: str | None) -> None:
    assert list(build_catalog([(name, launch_id, "")])) == ([app_id] if app_id else [])


def test_the_app_list_is_read_again_when_windows_was_too_busy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """JARVIS starts when the user signs in, which is when Windows is slowest."""
    answers: list[Any] = [TimeoutError(), OSError("busy"), [("Spotify", "Spotify.App!x", "")]]

    def installed_apps() -> Any:
        now = answers.pop(0)
        if isinstance(now, Exception):
            raise now
        return now

    waits: list[float] = []
    monkeypatch.setattr(runtime.time, "sleep", waits.append)
    ctx = SimpleNamespace(catalog={})
    adapter = SimpleNamespace(installed_apps=installed_apps)
    me: Any = SimpleNamespace(ctx=ctx, adapter=adapter)
    runtime.Runtime._find_apps(me)
    assert list(ctx.catalog) == ["spotify"]
    assert len(waits) == 2

    ctx.catalog, answers[:] = {}, [OSError("never")] * 50
    runtime.Runtime._find_apps(me)  # gives up some time
    assert ctx.catalog == {} and answers
