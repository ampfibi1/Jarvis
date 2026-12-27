"""Real mouse, keyboard and windows on a Mac. Runs only on CI's own Macs.

Never run this on a Mac someone is using: it takes over the mouse and keyboard.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.skipif(
    sys.platform != "darwin" or os.environ.get("JARVIS_REAL_DESKTOP_TESTS") != "1",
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
    ctx = ToolContext(adapter, apps, kill, launch_wait_s=40)
    ctx.catalog = build_catalog(adapter.installed_apps())
    yield Executor(ctx, AuditLog(None), timeout_s=60)
    if folder := os.environ.get("JARVIS_PICTURES"):
        name = request.node.name.replace("/", "-")
        (Path(folder) / f"{name}.jpg").write_bytes(adapter.capture(0, 1440, "jpeg").data)
    for window in adapter.list_windows():
        if window.is_elevated is False and window.process_name != "finder":
            subprocess.run(["kill", "-9", str(window.pid)], check=False)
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


def test_open_type_and_read_back(desktop: Any) -> None:
    assert "textedit" in desktop.ctx.catalog, sorted(desktop.ctx.catalog)
    opened = run(desktop, "open_application", app="textedit")
    process = opened["focused"]["process_name"]
    assert process == "textedit"
    time.sleep(2)
    run(desktop, "keyboard_type", text=TEXT, expected_process=process)
    boxes = wait_for(lambda: [e for e in look(desktop) if e.value == TEXT], 15)
    assert boxes, told(look(desktop))
    result = run(desktop, "type_into", element=boxes[0].ref, text="Second text", replace=True)
    assert result["box_now_contains"] == "Second text"
    assert "Second text" in run(desktop, "read_window")["text"]


def test_menus_by_name(desktop: Any) -> None:
    run(desktop, "open_application", app="textedit")
    time.sleep(1)
    before = len(desktop.ctx.adapter.list_windows())
    bar = [e for e in look(desktop) if e.role == "menuitem"]
    file = [e for e in bar if e.name == "File"]
    assert file, told(bar)
    run(desktop, "click_element", element=file[0].ref)
    new = wait_for(lambda: [e for e in look(desktop) if e.name == "New"], 5)
    assert new, told(look(desktop))
    run(desktop, "click_element", element=new[0].ref)
    windows = desktop.ctx.adapter.list_windows
    assert wait_for(lambda: len(windows()) > before, 5), windows()


def test_click_a_button_by_its_name(desktop: Any) -> None:
    adapter = desktop.ctx.adapter
    script = 'display dialog "Sure?" with title "Ask" buttons {"Refuse", "Agree"}'
    asked = subprocess.Popen(
        ["osascript", "-e", script], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
    )
    window = wait_for(lambda: [w for w in adapter.list_windows() if w.pid == asked.pid])
    assert window, [(w.title, w.process_name) for w in adapter.list_windows()]
    assert adapter.focus_window(window[0].hwnd), adapter.active_window()
    found = wait_for(lambda: [e for e in look(desktop) if e.name == "Agree"], 8)
    assert found, told(look(desktop))
    run(desktop, "click_element", element=found[0].ref)
    said, _ = asked.communicate(timeout=10)
    assert "Agree" in said


@pytest.fixture(scope="module")
def browsers() -> set[str]:
    """The very first time macOS checks each of them for a minute."""
    import Quartz

    def windows() -> set[str]:
        there = Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly, 0)
        return {w.get("kCGWindowOwnerName", "") for w in there if w["kCGWindowLayer"] == 0}

    ready = {"safari"}
    for app, name in (("chrome", "Google Chrome"), ("firefox", "Firefox")):
        subprocess.Popen(["open", "-a", name])  # it waits for ever if the check takes long
        if not wait_for(partial(lambda n: n in windows(), name), 90):
            print(name, "does not even open for a person here", windows())
            continue
        ready.add(app)
        time.sleep(3)
        subprocess.run(["osascript", "-e", f'quit app "{name}"'], check=False, timeout=60)
    return ready


@pytest.mark.parametrize("app", ["safari", "chrome", "firefox"])
def test_a_browser_tells_its_page(desktop: Any, browsers: set[str], app: str) -> None:
    from jarvis_desktop.security.scope import scope_of

    if app not in browsers:
        pytest.skip("macOS is still checking this browser for the first time")
    adapter = desktop.ctx.adapter
    run(desktop, "open_url", app=app, url="https://example.com/")
    active = wait_for(lambda: (w := adapter.active_window()) and "Example" in w.title and w, 40)
    assert active, [(w.title, w.process_name) for w in adapter.list_windows()]
    pages = wait_for(lambda: adapter.page_addresses(active.hwnd), 15)
    assert pages == ["https://example.com/"], told(look(desktop))
    scope = scope_of(adapter, active)
    assert scope is not None and scope.kind == "website" and scope.name == "example.com"
    assert "Example Domain" in run(desktop, "read_window")["text"]
    # A page of our own: others change.
    page = b"<title>Rooms</title><h1>Rooms</h1><a href='/kitchen'>To the kitchen</a>"
    seen: list[str] = []

    class Site(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            seen.append(self.path)
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(page)

    with ThreadingHTTPServer(("127.0.0.1", 0), Site) as site:
        threading.Thread(target=site.serve_forever, daemon=True).start()
        names = {"safari": "Safari", "chrome": "Google Chrome", "firefox": "Firefox"}
        address = f"http://127.0.0.1:{site.server_port}/"
        subprocess.run(["open", "-a", names[app], address], check=True, timeout=60)
        kitchen = partial(filter, lambda e: e.name == "To the kitchen")
        link = wait_for(lambda: adapter.active_window() and list(kitchen(look(desktop))), 30)
        assert link and link[0].role == "link", told(look(desktop))
        run(desktop, "click_element", element=link[0].ref)
        assert wait_for(lambda: "/kitchen" in seen, 10), seen
        site.shutdown()


def test_a_terminal_is_never_opened_nor_allowed_for_a_whole_task(desktop: Any) -> None:
    from jarvis_desktop.security.scope import scope_of

    assert not any("term" in a for a in desktop.ctx.catalog), sorted(desktop.ctx.catalog)
    adapter = desktop.ctx.adapter
    subprocess.run(["open", "-a", "Terminal"], check=True)
    mine = wait_for(lambda: [w for w in adapter.list_windows() if w.process_name == "terminal"])
    assert mine and mine[0].is_elevated is False
    assert scope_of(adapter, mine[0]) is None


def test_the_stop_keys_work_in_any_program(desktop: Any) -> None:
    from jarvis_desktop.runtime import stop_hotkey

    pressed = threading.Event()
    keys = stop_hotkey(pressed.set)
    assert keys.start()
    try:
        desktop.ctx.adapter.press_keys(["alt", "shift", "s"])
        assert not pressed.wait(1)
        desktop.ctx.adapter.press_keys(["win", "alt", "shift", "s"])
        assert pressed.wait(5)
    finally:
        keys.close()


def test_switching_between_windows(desktop: Any) -> None:
    adapter = desktop.ctx.adapter
    run(desktop, "open_application", app="textedit")
    run(desktop, "open_application", app="calculator")
    assert adapter.active_window().process_name == "calculator"
    title = next(w.title for w in adapter.list_windows() if w.process_name == "textedit")
    run(desktop, "switch_window", title=title)
    assert adapter.active_window().process_name == "textedit"
    # The one in front comes first; only a notice of macOS may be over it.
    ours = [w for w in adapter.list_windows() if w.process_name in ("textedit", "calculator")]
    assert ours[0].process_name == "textedit"
    adapter.press_keys(["alt", "tab"])
    assert wait_for(lambda: adapter.active_window().process_name == "calculator", 5)


def test_the_doctor_finds_nothing_wrong(desktop: Any) -> None:
    done = subprocess.run(
        [sys.executable, "-m", "jarvis_desktop.main", "doctor"], capture_output=True, text=True
    )
    print(done.stdout, done.stderr)
    assert done.returncode == 0, done.stdout + done.stderr
