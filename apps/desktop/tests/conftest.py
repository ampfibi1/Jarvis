from __future__ import annotations

import gc
import os
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from jarvis_desktop.api.app import AgentState, create_app
from jarvis_desktop.orchestration.executor import Executor
from jarvis_desktop.orchestration.killswitch import KillSwitch
from jarvis_desktop.security.apps import WINDOWS_APPS, AppResolver
from jarvis_desktop.storage.audit import AuditLog
from jarvis_desktop.tools.fake import FakeDesktopAdapter
from jarvis_desktop.tools.registry import ToolContext

# The tests never talk to the relay that is built into JARVIS.
os.environ["JARVIS_RELAY_URL"] = ""

TOKEN = "test-token-" + "x" * 32
PORT = 8765


@pytest.fixture(scope="module", autouse=True)
def windows_end_in_their_own_thread() -> Iterator[None]:
    """Tcl ends the whole program if what is left of a window is cleared away by another
    thread, for example one of a later test."""
    yield
    gc.collect()


@pytest.fixture
def fake_windows_env(tmp_path: Path) -> dict[str, str]:
    """A fake %SystemRoot% / %ProgramFiles% tree containing allowlisted exes."""
    sysroot = tmp_path / "Windows"
    (sysroot / "System32").mkdir(parents=True)
    (sysroot / "System32" / "notepad.exe").write_bytes(b"MZ")
    pf = tmp_path / "Program Files"
    edge = pf / "Microsoft" / "Edge" / "Application"
    edge.mkdir(parents=True)
    (edge / "msedge.exe").write_bytes(b"MZ")
    return {"SystemRoot": str(sysroot), "ProgramFiles": str(pf)}


@pytest.fixture
def kill() -> KillSwitch:
    return KillSwitch()


@pytest.fixture
def adapter(kill: KillSwitch, fake_windows_env: dict[str, str]) -> FakeDesktopAdapter:
    a = FakeDesktopAdapter(abort=kill.event, image_root=fake_windows_env["ProgramFiles"])
    a.launch_creates = {"notepad.exe": "notepad.exe", "msedge.exe": "msedge.exe"}
    return a


@pytest.fixture
def audit(tmp_path: Path) -> AuditLog:
    log = AuditLog(tmp_path / "logs" / "audit.jsonl")
    yield log
    log.close()


@pytest.fixture
def ctx(
    adapter: FakeDesktopAdapter, kill: KillSwitch, fake_windows_env: dict[str, str]
) -> ToolContext:
    return ToolContext(
        adapter=adapter,
        apps=AppResolver(WINDOWS_APPS, env=fake_windows_env),
        kill=kill,
        launch_wait_s=0.5,
        poll_interval_s=0.01,
    )


@pytest.fixture
def executor(ctx: ToolContext, audit: AuditLog) -> Executor:
    return Executor(ctx, audit, timeout_s=5)


@pytest.fixture
def state(executor: Executor) -> AgentState:
    return AgentState(token=TOKEN, port=PORT, executor=executor, auth_failure_delay_s=0)


@pytest.fixture
def client(state: AgentState) -> Iterator[TestClient]:
    app = create_app(state)
    # Context-managed so one event loop persists across requests, as under
    # uvicorn (otherwise each request's loop teardown joins worker threads).
    with TestClient(
        app,
        base_url=f"http://127.0.0.1:{PORT}",
        headers={"Authorization": f"Bearer {TOKEN}"},
    ) as c:
        yield c


def envelope(
    type_: str = "tool.invoke",
    payload: dict[str, Any] | None = None,
    *,
    issued_offset_s: float = 0,
    ttl_s: float = 30,
    request_id: str | None = None,
) -> dict[str, Any]:
    issued = datetime.now(UTC) + timedelta(seconds=issued_offset_s)
    return {
        "protocol": 1,
        "request_id": request_id or str(uuid.uuid4()),
        "issued_at": issued.isoformat(),
        "expires_at": (issued + timedelta(seconds=ttl_s)).isoformat(),
        "type": type_,
        "payload": payload or {},
    }


@pytest.fixture
def invoke(client: TestClient) -> Callable[..., Any]:
    def _invoke(tool: str, args: dict[str, Any] | None = None) -> Any:
        return client.post(
            "/v1/commands", json=envelope(payload={"tool": tool, "args": args or {}})
        )

    return _invoke
