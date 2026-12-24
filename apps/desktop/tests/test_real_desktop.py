"""Real mouse, keyboard and windows. Runs only on CI's throwaway Windows desktop.

Never run this on a PC someone is using: it takes over the mouse and keyboard.
Set JARVIS_REAL_DESKTOP_TESTS=1 to enable it.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import time
from collections.abc import Iterator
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
    adapter = win32.Win32DesktopAdapter(kill.event)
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

    before = desktop.ctx.adapter.active_window().rect
    maximize = next(e for e in elements if e.role == "button" and "Maximize" in e.name)
    run(desktop, "click_element", element=maximize.ref)
    time.sleep(1)
    after = desktop.ctx.adapter.active_window().rect
    assert after.width * after.height > before.width * before.height


def test_screen_and_start_menu(desktop: Any) -> None:
    from jarvis_desktop.security.catalog import build_catalog

    shot = desktop.ctx.adapter.capture(0, 1280, "jpeg")
    assert shot.data[:2] == b"\xff\xd8" and shot.width <= 1280
    found = desktop.ctx.adapter.installed_apps()
    assert found
    assert not any("powershell" in a or "prompt" in a for a in build_catalog(found))
