"""Real mouse, keyboard and windows on Linux with X11. Runs only on CI's own desktop.

Never run this on a PC someone is using: it takes over the mouse and keyboard.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.skipif(
    sys.platform != "linux" or os.environ.get("JARVIS_REAL_DESKTOP_TESTS") != "1",
    reason="takes over the real mouse and keyboard; CI only",
)

TEXT = 'Hello from JARVIS: "50% off" <a@b.c> - আমি ভালো আছি, привет 😀'


@pytest.fixture
def desktop(request: Any) -> Iterator[Any]:
    from jarvis_desktop.orchestration.executor import Executor
    from jarvis_desktop.orchestration.killswitch import KillSwitch
    from jarvis_desktop.runtime import build_adapter
    from jarvis_desktop.security.apps import AppResolver, load_apps
    from jarvis_desktop.security.catalog import build_catalog
    from jarvis_desktop.storage.audit import AuditLog
    from jarvis_desktop.tools.registry import ToolContext

    kill = KillSwitch()
    apps = AppResolver(load_apps(None))
    adapter = build_adapter(False, kill.event, apps)
    time.sleep(1)
    ctx = ToolContext(adapter, apps, kill, launch_wait_s=40)
    ctx.catalog = build_catalog(adapter.installed_apps())
    yield Executor(ctx, AuditLog(None), timeout_s=60)
    if folder := os.environ.get("JARVIS_PICTURES"):
        name = request.node.name.replace("/", "-")
        (Path(folder) / f"{name}.jpg").write_bytes(adapter.capture(0, 1440, "jpeg").data)
    for window in adapter.list_windows():
        subprocess.run(["sudo", "kill", "-9", str(window.pid)], check=False)
    time.sleep(1)


def run(executor: Any, tool: str, **args: Any) -> dict[str, Any]:
    return asyncio.run(executor.invoke(tool, args, origin="ai", approved_by="test"))


def look(executor: Any) -> list[Any]:
    ctx = executor.ctx
    active = ctx.adapter.active_window()
    assert active is not None
    elements = ctx.adapter.read_controls(active.hwnd)
    ctx.seen = (active.hwnd, elements)
    return elements


def wait_for(what: Callable[[], Any], seconds: float = 20) -> Any:
    end = time.monotonic() + seconds
    while True:
        found = what()
        if found or time.monotonic() > end:
            return found
        time.sleep(0.3)


def told(elements: list[Any]) -> list[Any]:
    return [(e.role, e.name, e.value, e.rect) for e in elements]


def tree(executor: Any) -> str:
    """All that a program tells about its window, also what JARVIS leaves out."""
    reader = executor.ctx.adapter._atspi
    window = executor.ctx.adapter.active_window()

    def walk(deadline: float) -> list[str]:
        frame = reader._frame(window, deadline)
        nodes = [frame, *reader._walk(frame, deadline)] if frame else []
        return [
            f"{'  ' * len(n.order)}{n.role} {n.name[:40]!r} {n.rect} {n.states:x} {len(n.children)}"
            for n in nodes
        ]

    return "\n".join([str(window), *reader._read(walk, 10)])


@pytest.mark.parametrize("app", ["mousepad", "text-editor", "featherpad"])
def test_open_type_and_read_back(desktop: Any, app: str) -> None:
    assert app in desktop.ctx.catalog, sorted(desktop.ctx.catalog)
    opened = run(desktop, "open_application", app=app)
    process = opened["focused"]["process_name"]
    time.sleep(2)
    run(desktop, "keyboard_type", text=TEXT, expected_process=process)
    boxes = wait_for(lambda: [e for e in look(desktop) if TEXT[:20] in e.value], 8)
    assert boxes, told(look(desktop))
    assert boxes[0].value == TEXT
    result = run(desktop, "type_into", element=boxes[0].ref, text="Second text", replace=True)
    assert result["box_now_contains"] == "Second text"
    assert "Second text" in run(desktop, "read_window")["text"]


@pytest.mark.parametrize(
    ("command", "button"),
    [
        (["yad", "--title=Ask", "--text=Sure?", "--button=Agree:0", "--button=Refuse:1"], "Agree"),
        (["zenity", "--question", "--title=Ask", "--text=Sure?", "--ok-label=Agree"], "Agree"),
        (["kdialog", "--title", "Ask", "--yesno", "Sure?", "--yes-label", "Agree"], "Agree"),
    ],
    ids=["gtk3", "gtk4", "qt"],
)
def test_click_a_button_by_its_name(desktop: Any, command: list[str], button: str) -> None:
    adapter = desktop.ctx.adapter
    asked = subprocess.Popen(command)
    window = wait_for(lambda: [w for w in adapter.list_windows() if "Ask" in w.title])
    assert window, [w.title for w in adapter.list_windows()]
    assert window[0].pid == asked.pid
    assert adapter.focus_window(window[0].hwnd)
    found = wait_for(lambda: [e for e in look(desktop) if button in e.name], 8)
    assert found, told(look(desktop))
    run(desktop, "click_element", element=found[0].ref)
    ended = wait_for(lambda: asked.poll() is not None, 5)
    assert ended and asked.returncode == 0, (window[0].rect, told(look(desktop)))


@pytest.mark.parametrize("app", ["firefox", "chrome"])
def test_a_browser_tells_its_page(desktop: Any, app: str) -> None:
    from jarvis_desktop.security.scope import scope_of

    adapter = desktop.ctx.adapter
    run(desktop, "open_url", app=app, url="https://example.com/")
    active = wait_for(lambda: (w := adapter.active_window()) and "Example" in w.title and w, 40)
    assert active, [(w.title, w.process_name) for w in adapter.list_windows()]
    pages = wait_for(lambda: adapter.page_addresses(active.hwnd), 15)
    assert pages == ["https://example.com/"], tree(desktop)
    scope = scope_of(adapter, active)
    assert scope is not None and scope.kind == "website" and scope.name == "example.com"
    assert "Example Domain" in run(desktop, "read_window")["text"]
    # The browser tells its own buttons first and the page a moment later.
    assert wait_for(lambda: any(e.role == "link" for e in look(desktop))), told(look(desktop))


def test_windows_of_root_are_refused(desktop: Any) -> None:
    from jarvis_desktop.tools.registry import ToolError

    adapter = desktop.ctx.adapter
    subprocess.Popen(
        ["sudo", "--preserve-env=DISPLAY,XAUTHORITY", "xterm", "-title", "Root", "-e", "cat"]
    )
    root = wait_for(lambda: [w for w in adapter.list_windows() if w.title == "Root"])
    assert root and root[0].is_elevated is True
    assert adapter.focus_window(root[0].hwnd)
    with pytest.raises(ToolError, match="elevated"):
        run(desktop, "keyboard_type", text="x")


def test_a_terminal_is_never_opened_nor_allowed_for_a_whole_task(desktop: Any) -> None:
    from jarvis_desktop.security.scope import scope_of

    assert not any("term" in a for a in desktop.ctx.catalog), sorted(desktop.ctx.catalog)
    adapter = desktop.ctx.adapter
    subprocess.Popen(["xterm", "-title", "Mine", "-e", "cat"])
    mine = wait_for(lambda: [w for w in adapter.list_windows() if w.title == "Mine"])
    assert mine and mine[0].is_elevated is False
    assert scope_of(adapter, mine[0]) is None


def test_the_stop_keys_work_in_any_program(desktop: Any) -> None:
    from jarvis_desktop.runtime import stop_hotkey

    pressed = threading.Event()
    keys = stop_hotkey(pressed.set)
    assert keys.start()
    try:
        assert not stop_hotkey(lambda: None).start(), "the keys are taken now"
        desktop.ctx.adapter.press_keys(["ctrl", "alt", "shift", "s"])
        assert pressed.wait(5)
    finally:
        keys.close()


def test_switching_between_windows(desktop: Any) -> None:
    adapter = desktop.ctx.adapter
    for title in ("One", "Two"):
        subprocess.Popen(["xterm", "-title", title, "-e", "cat"])
        assert wait_for(lambda t=title: [w for w in adapter.list_windows() if w.title == t])
    run(desktop, "switch_window", title="One")
    assert adapter.active_window().title == "One"
    adapter.press_keys(["alt", "tab"])
    assert wait_for(lambda: adapter.active_window().title == "Two", 5), adapter.list_windows()
    assert adapter.list_windows()[0].title == "Two"  # the one in front comes first


def test_the_doctor_finds_nothing_wrong(desktop: Any) -> None:
    done = subprocess.run(
        [sys.executable, "-m", "jarvis_desktop.main", "doctor"], capture_output=True, text=True
    )
    print(done.stdout, done.stderr)
    assert done.returncode == 0, done.stdout + done.stderr
