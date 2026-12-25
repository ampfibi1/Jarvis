"""JARVIS as a tool for other AI programs, against the real API with a fake desktop."""

# ruff: noqa: F811 - the imported fixtures are used as arguments
from __future__ import annotations

import io
import json
import threading
import time
from typing import Any

import pytest
from test_tasks import (  # noqa: F401  (fixtures)
    act,
    ai,
    ai_state,
    cmd,
    done,
    provider,
    task_state,
    wait_until,
)

from conftest import envelope
from jarvis_desktop.ai.models import AgentDecision
from jarvis_desktop.mcp import PROTOCOLS, TOOLS, McpServer


class Client:
    """The AgentClient's methods on top of the test client."""

    def __init__(self, ai: Any) -> None:
        self.ai = ai

    def request(self, method: str, path: str) -> tuple[int, Any]:
        r = self.ai.request(method, path)
        return r.status_code, r.json()

    def command(self, type_: str, payload: dict[str, Any]) -> tuple[int, Any]:
        r = self.ai.post("/v1/commands", json=envelope(type_, payload))
        return r.status_code, r.json()

    def status(self) -> tuple[int, Any]:
        return self.request("GET", "/v1/status")

    def stop(self) -> tuple[int, Any]:
        return self.request("POST", "/v1/stop")


@pytest.fixture
def mcp(ai) -> McpServer:
    return McpServer(lambda: Client(ai), wait_s=5, poll_s=0.02)


def call(server: McpServer, tool: str, **args: Any) -> tuple[str, bool]:
    r = server.handle(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": tool, "arguments": args},
        }
    )
    assert r is not None
    return r["result"]["content"][0]["text"], r["result"]["isError"]


def test_greets_in_the_version_asked_for(mcp) -> None:
    def hello(version: str) -> Any:
        m = {"jsonrpc": "2.0", "id": 0, "method": "initialize"}
        return mcp.handle({**m, "params": {"protocolVersion": version}})["result"]

    assert hello("2025-06-18")["protocolVersion"] == "2025-06-18"
    assert hello("1999-01-01")["protocolVersion"] == PROTOCOLS[0]
    assert mcp.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    assert mcp.handle({"jsonrpc": "2.0", "id": 1, "method": "nope"})["error"]["code"] == -32601
    assert mcp.handle([1])["error"]["code"] == -32600


def test_offers_no_way_to_click_or_approve() -> None:
    names = " ".join(t["name"] for t in TOOLS)
    assert not any(w in names for w in ("approve", "click", "type", "resume"))


def test_does_a_task_and_reports_it(mcp, provider) -> None:
    provider.decisions = [act("open_application", '{"app": "notepad"}', "Open Notepad"), done()]
    text, failed = call(mcp, "jarvis_do", task="open notepad and look")
    assert not failed and "state: completed" in text and "[succeeded] Open Notepad" in text


def test_waits_for_the_users_approval(mcp, ai, provider) -> None:
    provider.decisions = [act("keyboard_press", '{"key": "enter"}', "Press Enter"), done()]
    text, _ = call(mcp, "jarvis_do", task="send it")
    assert "state: awaiting_approval" in text and "phone or PC" in text
    task_id = text.split("task_id: ")[1].split("\n")[0]
    assert "cancelled" in call(mcp, "jarvis_cancel", task_id=task_id)[0] or wait_until(
        ai, task_state("cancelled")
    )


def test_passes_on_questions_and_answers(mcp, provider) -> None:
    ask = AgentDecision(status="need_user_input", question="Which one?")
    provider.decisions = [ask, done("The blue one.")]
    text, _ = call(mcp, "jarvis_do", task="pick one")
    assert "question: Which one?" in text
    task_id = text.split("task_id: ")[1].split("\n")[0]
    for _ in range(100):
        text, failed = call(mcp, "jarvis_answer", task_id=task_id, answer="blue")
        if "The blue one." in text:
            break
        time.sleep(0.02)
        text, failed = call(mcp, "jarvis_status", task_id=task_id)
        if "completed" in text:
            break
    assert not failed and "The blue one." in text


@pytest.mark.parametrize(
    ("tool", "args", "words"),
    [
        ("jarvis_click", {}, "no such tool"),
        ("jarvis_do", {}, "missing: task"),
        ("jarvis_do", {"task": 5}, "text"),
        ("jarvis_do", {"task": "x", "approve": "yes"}, "arguments are"),
        ("jarvis_status", {"task_id": "nope"}, "no task with this id"),
        ("jarvis_cancel", {"task_id": "nope"}, "INVALID_ENVELOPE"),
    ],
)
def test_wrong_calls_are_explained(mcp, tool: str, args: dict[str, Any], words: str) -> None:
    text, failed = call(mcp, tool, **args)
    assert failed and words in text


def test_status_stop_and_routines(mcp) -> None:
    assert call(mcp, "jarvis_status")[0].startswith("JARVIS is ready")
    assert call(mcp, "jarvis_routines")[0] == "None saved."
    assert call(mcp, "jarvis_stop")[0].startswith("Stopped")
    text, failed = call(mcp, "jarvis_do", task="go on")
    assert failed and "AGENT_STOPPED" in text


def test_says_when_jarvis_is_not_running() -> None:
    def gone() -> Any:
        raise FileNotFoundError

    text, failed = call(McpServer(gone), "jarvis_status")
    assert failed and "not running" in text


def test_serves_lines_and_stays_reachable_while_it_waits() -> None:
    waiting = threading.Event()

    class Slow(McpServer):
        def call(self, name: str, args: dict[str, Any]) -> str:
            if name == "jarvis_stop":
                waiting.set()
                return "stopped"
            return "waited" if waiting.wait(5) else "nobody came"

    def request(ident: int, name: str) -> bytes:
        params = {"name": name, "arguments": {}}
        m = {"jsonrpc": "2.0", "id": ident, "method": "tools/call", "params": params}
        return json.dumps(m).encode() + b"\n"

    source = request(1, "jarvis_do") + b"\n{broken\n" + request(2, "jarvis_stop")
    sink = io.BytesIO()
    Slow(lambda: None).serve(io.BytesIO(source), sink)
    replies = {m["id"]: m for m in map(json.loads, sink.getvalue().splitlines())}
    assert replies[None]["error"]["code"] == -32700
    assert replies[1]["result"]["content"][0]["text"] == "waited"
    assert replies[2]["result"]["content"][0]["text"] == "stopped"


def test_half_an_emoji_still_gets_an_answer() -> None:
    asked = b'{"jsonrpc": "2.0", "id": "\\ud83d", "method": "cut \\ud83d"}\n'
    out = io.BytesIO()
    McpServer(lambda: None).serve(io.BytesIO(asked), out)
    assert json.loads(out.getvalue())["error"]["code"] == -32601


def test_a_message_nested_too_deep_does_not_end_the_server() -> None:
    asked = b"[" * 60_000 + b'\n{"jsonrpc": "2.0", "id": 1, "method": "ping"}\n'
    out = io.BytesIO()
    McpServer(lambda: None).serve(io.BytesIO(asked), out)
    first, second = (json.loads(line) for line in out.getvalue().splitlines())
    assert first["error"]["code"] == -32700 and second == {"jsonrpc": "2.0", "id": 1, "result": {}}
