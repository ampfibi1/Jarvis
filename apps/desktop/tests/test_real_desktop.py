"""Real mouse, keyboard and windows. Runs only on CI's throwaway Windows desktop.

Never run this on a PC someone is using: it takes over the mouse and keyboard.
Set JARVIS_REAL_DESKTOP_TESTS=1 to enable it.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from dataclasses import replace
from typing import Any

import pytest

pytestmark = pytest.mark.skipif(
    sys.platform != "win32" or os.environ.get("JARVIS_REAL_DESKTOP_TESTS") != "1",
    reason="takes over the real mouse and keyboard; CI only",
)

TEXT = "Hello from JARVIS - আমি ভালো আছি"


@pytest.fixture
def desktop() -> Iterator[Any]:
    from jarvis_desktop.orchestration.executor import Executor
    from jarvis_desktop.orchestration.killswitch import KillSwitch
    from jarvis_desktop.security.apps import AppResolver, load_apps
    from jarvis_desktop.storage.audit import AuditLog
    from jarvis_desktop.tools import win32
    from jarvis_desktop.tools.registry import ToolContext

    win32.set_dpi_awareness()
    kill = KillSwitch()

    class CiAdapter(win32.Win32DesktopAdapter):
        """CI runs everything, tests included, as administrator, and JARVIS rightly
        refuses to control administrator windows. Only here, call them normal."""

        def _window_info(self, hwnd: int) -> Any:
            return replace(super()._window_info(hwnd), is_elevated=False)

    adapter = CiAdapter(kill.event)
    executor = Executor(ToolContext(adapter, AppResolver(load_apps(None)), kill), AuditLog(None))
    yield executor
    taskkill = os.path.expandvars(r"%SystemRoot%\System32\taskkill.exe")
    subprocess.run([taskkill, "/IM", "notepad.exe", "/F"], capture_output=True, check=False)


def run(executor: Any, tool: str, **args: Any) -> dict[str, Any]:
    return asyncio.run(executor.invoke(tool, args, origin="ai", approved_by="test"))


def look(executor: Any) -> list[Any]:
    """What the planner does before each step."""
    ctx = executor.ctx
    active = ctx.adapter.active_window()
    assert active is not None
    elements = ctx.adapter.read_controls(active.hwnd)
    ctx.seen = (active.hwnd, elements)
    return elements


def test_open_type_read_back_and_click_by_name(desktop: Any) -> None:
    run(desktop, "open_application", app="notepad")
    time.sleep(1)
    run(desktop, "keyboard_type", text=TEXT, expected_process="notepad.exe")
    time.sleep(1)
    elements = look(desktop)
    assert any(TEXT in e.value for e in elements if e.role in ("edit", "document")), [
        (e.role, e.name, e.value) for e in elements
    ]

    box = next(e for e in elements if TEXT in e.value)
    result = run(desktop, "type_into", element=box.ref, text="Second text", replace=True)
    assert result["box_now_contains"] == "Second text"

    elements = look(desktop)
    before = desktop.ctx.adapter.active_window().rect
    maximize = next(e for e in elements if e.role == "button" and "Maximize" in e.name)
    run(desktop, "click_element", element=maximize.ref)
    time.sleep(1)
    after = desktop.ctx.adapter.active_window().rect
    assert after.width * after.height > before.width * before.height


def test_administrator_windows_are_refused(desktop: Any) -> None:
    from jarvis_desktop.tools import win32
    from jarvis_desktop.tools.registry import ToolError

    run(desktop, "open_application", app="notepad")
    real = win32.Win32DesktopAdapter(desktop.kill.event)
    active = real.active_window()
    if active is None or not active.is_elevated:
        pytest.skip("this machine does not run apps as administrator")
    desktop.ctx.adapter = real
    with pytest.raises(ToolError, match="elevated"):
        run(desktop, "keyboard_type", text="x", expected_process="notepad.exe")


def test_alt_tab_swaps_the_two_windows(desktop: Any) -> None:
    """What "Switch window" on the phone presses."""
    adapter = desktop.ctx.adapter

    def in_front(hwnd: int) -> bool:
        for _ in range(50):
            now = adapter.active_window()
            if now is not None and now.hwnd == hwnd:
                return True
            time.sleep(0.1)
        return False

    run(desktop, "open_application", app="notepad")
    notepad = adapter.active_window().hwnd
    code = "import tkinter as t; r = t.Tk(); r.title('JARVIS other window'); r.mainloop()"
    other = subprocess.Popen([sys.executable, "-c", code])
    try:
        found: list[int] = []
        for _ in range(100):
            found = [w.hwnd for w in adapter.list_windows() if w.title == "JARVIS other window"]
            if found:
                break
            time.sleep(0.1)
        adapter.focus_window(found[0])
        assert in_front(found[0])
        time.sleep(1)  # Windows notes the order for Alt+Tab a little later
        adapter.press_keys(["alt", "tab"])
        assert in_front(notepad)
        adapter.press_keys(["alt", "tab"])
        assert in_front(found[0])
    finally:
        other.kill()


def test_screen_and_start_menu(desktop: Any) -> None:
    from jarvis_desktop.security.catalog import build_catalog

    shot = desktop.ctx.adapter.capture(0, 1280, "jpeg")
    assert shot.data[:2] == b"\xff\xd8" and shot.width <= 1280
    found = desktop.ctx.adapter.installed_apps()
    assert found
    assert not any("powershell" in a or "prompt" in a for a in build_catalog(found))


@pytest.mark.parametrize("packaged", [False, True], ids=["program", "store"])
def test_the_words_of_a_search_reach_the_browser(
    packaged: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The Store version opens pages through Explorer, which has its own ideas about commands."""
    from http.server import BaseHTTPRequestHandler, HTTPServer

    from jarvis_desktop.tools import package

    asked: list[str] = []

    class Page(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            asked.append(self.path)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, *_: Any) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(package, "is_packaged", lambda: packaged)
    wanted = "/results?search_query=cute+cats%2C+c%2B%2B&page=1"
    try:
        package.open_page(f"http://127.0.0.1:{server.server_port}{wanted}")
        deadline = time.monotonic() + 40
        while wanted not in asked and time.monotonic() < deadline:
            time.sleep(0.2)
    finally:
        server.shutdown()
    assert wanted in asked, asked
