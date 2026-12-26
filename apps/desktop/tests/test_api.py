"""Mocked integration: FastAPI app + executor + policy + FakeDesktopAdapter.

Exercises the full request pipeline in-process. No real desktop input occurs.
"""

from __future__ import annotations

import json
import threading
import uuid
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from conftest import PORT, TOKEN, envelope
from jarvis_desktop.api.app import AgentState, create_app


def code(resp) -> str:
    body = resp.json()
    assert body["type"] == "error", body
    return body["payload"]["code"]


# --- transport / auth -------------------------------------------------------


def test_healthz_needs_no_auth(state: AgentState) -> None:
    c = TestClient(create_app(state), base_url=f"http://127.0.0.1:{PORT}")
    assert c.get("/v1/healthz").json() == {"ok": True, "app": "JARVIS"}


def test_missing_and_wrong_token(state: AgentState) -> None:
    c = TestClient(create_app(state), base_url=f"http://127.0.0.1:{PORT}")
    r = c.get("/v1/status")
    assert r.status_code == 401 and code(r) == "UNAUTHORIZED"
    r = c.get("/v1/status", headers={"Authorization": "Bearer nope"})
    assert r.status_code == 401
    r = c.post(
        "/v1/commands", json=envelope("status.get"), headers={"Authorization": "Bearer nope"}
    )
    assert r.status_code == 401


def test_auth_failures_are_rate_limited(state: AgentState) -> None:
    c = TestClient(create_app(state), base_url=f"http://127.0.0.1:{PORT}")
    statuses = [
        c.get("/v1/status", headers={"Authorization": "Bearer x"}).status_code for _ in range(15)
    ]
    assert statuses[0] == 401 and statuses[-1] == 429


def test_token_query_param_not_accepted(state: AgentState) -> None:
    c = TestClient(create_app(state), base_url=f"http://127.0.0.1:{PORT}")
    assert c.get(f"/v1/status?token={TOKEN}").status_code == 401


def test_wrong_host_header_rejected(state: AgentState) -> None:
    for host in ("evil.example:8765", f"127.0.0.1:{PORT + 1}", "attacker.com"):
        c = TestClient(
            create_app(state),
            base_url=f"http://{host}",
            headers={"Authorization": f"Bearer {TOKEN}"},
        )
        r = c.get("/v1/status")
        assert r.status_code == 421 and code(r) == "FORBIDDEN"
    ok = TestClient(
        create_app(state),
        base_url=f"http://localhost:{PORT}",
        headers={"Authorization": f"Bearer {TOKEN}"},
    )
    assert ok.get("/v1/status").status_code == 200


def test_browser_origin_rejected(client: TestClient) -> None:
    r = client.get("/v1/status", headers={"Origin": "https://evil.example"})
    assert r.status_code == 403
    r = client.post("/v1/commands", json=envelope("status.get"), headers={"Origin": "null"})
    assert r.status_code == 403


def test_docs_disabled_by_default(client: TestClient) -> None:
    for path in ("/docs", "/openapi.json", "/redoc"):
        assert client.get(path).status_code == 404


def test_no_cors_headers(client: TestClient) -> None:
    r = client.get("/v1/status")
    assert "access-control-allow-origin" not in r.headers
    assert r.headers["cache-control"] == "no-store"


# --- envelope ---------------------------------------------------------------


def test_status_envelope(client: TestClient) -> None:
    body = client.get("/v1/status").json()
    assert body["type"] == "status" and body["protocol"] == 1
    assert body["payload"]["state"] == "ready" and body["payload"]["adapter"] == "fake"
    uuid.UUID(body["event_id"]), uuid.UUID(body["boot_id"])


def test_event_seq_is_monotonic(client: TestClient) -> None:
    seqs = [client.get("/v1/status").json()["seq"] for _ in range(3)]
    assert seqs == sorted(seqs) and len(set(seqs)) == 3


def test_invalid_json_and_envelope(client: TestClient) -> None:
    r = client.post(
        "/v1/commands", content=b"{not json", headers={"Content-Type": "application/json"}
    )
    assert code(r) == "INVALID_ENVELOPE"
    bad = envelope("status.get")
    bad["extra"] = 1
    assert code(client.post("/v1/commands", json=bad)) == "INVALID_ENVELOPE"
    bad = envelope("rm -rf")
    assert code(client.post("/v1/commands", json=bad)) == "INVALID_ENVELOPE"
    bad = envelope("status.get")
    bad["issued_at"] = "2026-12-14T12:00:00"  # naive timestamp
    assert code(client.post("/v1/commands", json=bad)) == "INVALID_ENVELOPE"
    bad = envelope("status.get")
    bad["protocol"] = 2
    assert code(client.post("/v1/commands", json=bad)) == "UNSUPPORTED_PROTOCOL"


def test_payload_too_large(client: TestClient) -> None:
    env = envelope(payload={"tool": "keyboard_type", "args": {"text": "a" * 70_000}})
    r = client.post(
        "/v1/commands",
        content=json.dumps(env).encode(),
        headers={"Content-Type": "application/json"},
    )
    assert r.status_code == 413


def test_expired_future_and_replayed(client: TestClient) -> None:
    r = client.post("/v1/commands", json=envelope("status.get", issued_offset_s=-50, ttl_s=30))
    assert code(r) == "EXPIRED"
    r = client.post("/v1/commands", json=envelope("status.get", issued_offset_s=120))
    assert code(r) == "CLOCK_SKEW"
    r = client.post("/v1/commands", json=envelope("status.get", ttl_s=600))
    assert code(r) == "EXPIRED"
    env = envelope(payload={"tool": "get_active_window", "args": {}})
    assert client.post("/v1/commands", json=env).status_code == 200
    r = client.post("/v1/commands", json=env)
    assert r.status_code == 409 and code(r) == "DUPLICATE_REQUEST"


# --- tools ------------------------------------------------------------------


def test_tools_listing(client: TestClient) -> None:
    names = {t["name"] for t in client.get("/v1/tools").json()["tools"]}
    assert "keyboard_type" in names
    assert not names & {"run_shell", "powershell", "execute", "delete_file"}


def test_unknown_tool_and_bad_args(invoke) -> None:
    assert code(invoke("run_shell", {"cmd": "whoami"})) == "UNKNOWN_TOOL"
    assert code(invoke("mouse_click", {"x": 1})) == "INVALID_ARGS"
    r = invoke("mouse_click", {"x": 1, "y": 1, "extra": True})
    assert r.status_code == 422 and code(r) == "INVALID_ARGS"


def test_invalid_args_message_does_not_echo_values(invoke) -> None:
    r = invoke("keyboard_type", {"text": "secret-password\n"})
    assert code(r) == "INVALID_ARGS"
    assert "secret-password" not in r.text


def test_screenshot(invoke, adapter) -> None:
    r = invoke("capture_screenshot")
    assert r.status_code == 200
    result = r.json()["payload"]["result"]
    assert result["mime"] == "image/png" and result["image_base64"]
    assert result["origin_x"] == -1280  # virtual screen includes left monitor
    assert code(invoke("capture_screenshot", {"monitor": 5})) == "INVALID_ARGS"


def test_active_and_list_windows(invoke, adapter) -> None:
    w = adapter.add_window("notepad.exe", "Doc - Notepad")
    adapter.foreground = w.hwnd
    r = invoke("get_active_window").json()["payload"]["result"]
    assert r["window"]["process_name"] == "notepad.exe"
    r = invoke("list_open_windows").json()["payload"]["result"]
    assert len(r["windows"]) == 1


def test_open_allowlisted_app_launches_and_focuses(invoke, adapter) -> None:
    r = invoke("open_application", {"app": "notepad"})
    assert r.status_code == 200, r.json()
    res = r.json()["payload"]["result"]
    assert res["new_window"] is True and res["focused"]["process_name"] == "notepad.exe"
    launched = [c for c in adapter.calls if c[0] == "launch"]
    assert len(launched) == 1 and launched[0][1].endswith("notepad.exe")


def test_open_non_allowlisted_or_missing_app(invoke, adapter) -> None:
    assert code(invoke("open_application", {"app": "cmd"})) == "APP_NOT_ALLOWED"
    assert code(invoke("open_application", {"app": "chrome"})) == "APP_NOT_FOUND"
    assert not [c for c in adapter.calls if c[0] == "launch"]


def test_open_app_with_no_window_times_out(invoke, adapter) -> None:
    adapter.launch_creates = {}
    assert code(invoke("open_application", {"app": "notepad"})) == "TOOL_TIMEOUT"


def test_focus_window(invoke, adapter) -> None:
    assert code(invoke("focus_window", {"app": "notepad"})) == "TOOL_FAILED"  # none open
    w = adapter.add_window("notepad.exe")
    r = invoke("focus_window", {"app": "notepad"})
    assert r.status_code == 200 and adapter.foreground == w.hwnd
    adapter.focus_succeeds = False
    adapter.foreground = None
    assert code(invoke("focus_window", {"app": "notepad"})) == "FOCUS_FAILED"
    assert code(invoke("focus_window", {"app": "regedit"})) == "APP_NOT_ALLOWED"


def _focus_notepad(adapter, elevated=False):
    w = adapter.add_window("notepad.exe", elevated=elevated)
    adapter.foreground = w.hwnd
    return w


def test_click_type_in_harmless_app(invoke, adapter) -> None:
    _focus_notepad(adapter)
    assert (
        invoke("mouse_click", {"x": 200, "y": 200, "expected_process": "notepad.exe"}).status_code
        == 200
    )
    r = invoke("keyboard_type", {"text": "Hello আমি বাংলা লিখছি", "expected_process": "notepad.exe"})
    assert r.status_code == 200 and r.json()["payload"]["result"] == {"typed_chars": 21}
    assert invoke("keyboard_hotkey", {"keys": ["ctrl", "a"]}).status_code == 200
    assert invoke("keyboard_press", {"key": "tab"}).status_code == 200
    assert invoke("mouse_scroll", {"x": 200, "y": 200, "notches": -3}).status_code == 200
    kinds = [c[0] for c in adapter.calls]
    assert kinds == ["mouse_click", "type_text", "press_keys", "press_keys", "mouse_scroll"]


def test_coordinates_out_of_bounds(invoke, adapter) -> None:
    _focus_notepad(adapter)
    assert code(invoke("mouse_click", {"x": 5000, "y": 10})) == "OUT_OF_BOUNDS"
    assert code(invoke("mouse_move", {"x": -1281, "y": 10})) == "OUT_OF_BOUNDS"
    # Inside the virtual-screen box but in the gap below the shorter monitor.
    assert code(invoke("mouse_click", {"x": -100, "y": 1050})) == "OUT_OF_BOUNDS"
    assert invoke("mouse_move", {"x": -100, "y": 500}).status_code == 200  # left monitor
    assert not [c for c in adapter.calls if c[0] == "mouse_click"]


def test_expected_process_mismatch(invoke, adapter) -> None:
    w = adapter.add_window("msedge.exe")
    adapter.foreground = w.hwnd
    r = invoke("keyboard_type", {"text": "hi", "expected_process": "notepad.exe"})
    assert code(r) == "FOCUS_MISMATCH"
    assert not [c for c in adapter.calls if c[0] == "type_text"]


def test_same_named_exe_outside_trusted_roots_is_not_the_app(invoke, adapter, tmp_path) -> None:
    # A "notepad.exe" dropped in Downloads must not count as the allowlisted
    # Notepad: not for expected_process, focus_window or open_application.
    fake = str(tmp_path / "Users" / "me" / "Downloads" / "notepad.exe")
    w = adapter.add_window("notepad.exe", image_path=fake)
    adapter.foreground = w.hwnd
    r = invoke("keyboard_type", {"text": "hi", "expected_process": "notepad.exe"})
    assert code(r) == "FOCUS_MISMATCH"
    assert code(invoke("focus_window", {"app": "notepad"})) == "TOOL_FAILED"
    assert not [c for c in adapter.calls if c[0] == "type_text"]


def test_unknown_image_path_fails_closed(invoke, adapter) -> None:
    adapter.image_root = None
    w = adapter.add_window("notepad.exe")
    adapter.foreground = w.hwnd
    r = invoke("keyboard_type", {"text": "hi", "expected_process": "notepad.exe"})
    assert code(r) == "FOCUS_MISMATCH"


def test_image_path_is_never_returned(invoke, adapter) -> None:
    _focus_notepad(adapter)
    body = invoke("list_open_windows").json()
    assert "image_path" not in json.dumps(body)
    assert "FakeApps" not in json.dumps(body)


def test_elevated_or_unknown_target_refused(invoke, adapter) -> None:
    _focus_notepad(adapter, elevated=True)
    assert code(invoke("keyboard_type", {"text": "hi"})) == "TARGET_ELEVATED"
    _focus_notepad(adapter, elevated=None)
    assert code(invoke("mouse_click", {"x": 10, "y": 10})) == "TARGET_ELEVATED"


def test_approval_required_actions_do_not_execute(invoke, adapter) -> None:
    _focus_notepad(adapter)
    for tool, args in [
        ("keyboard_press", {"key": "enter"}),
        ("keyboard_hotkey", {"keys": ["alt", "f4"]}),
        ("keyboard_hotkey", {"keys": ["ctrl", "enter"]}),
        ("keyboard_hotkey", {"keys": ["ctrl", "s"]}),
    ]:
        r = invoke(tool, args)
        assert r.status_code == 403 and code(r) == "APPROVAL_REQUIRED"
    assert not [c for c in adapter.calls if c[0] == "press_keys"]


def test_denied_hotkeys(invoke, adapter) -> None:
    _focus_notepad(adapter)
    assert code(invoke("keyboard_hotkey", {"keys": ["win", "r"]})) == "POLICY_DENIED"
    assert code(invoke("keyboard_hotkey", {"keys": ["ctrl", "shift", "esc"]})) == "POLICY_DENIED"
    assert code(invoke("keyboard_hotkey", {"keys": ["alt", "tab"]})) == "POLICY_DENIED"


def test_caller_risk_hints_are_ignored(client: TestClient, adapter) -> None:
    _focus_notepad(adapter)
    env = envelope(
        payload={"tool": "keyboard_press", "args": {"key": "enter", "requires_approval": False}}
    )
    assert code(client.post("/v1/commands", json=env)) == "INVALID_ARGS"
    env = envelope(payload={"tool": "keyboard_press", "args": {"key": "enter"}, "risk": "low"})
    assert code(client.post("/v1/commands", json=env)) == "INVALID_ENVELOPE"


# --- emergency stop ---------------------------------------------------------


def test_emergency_stop_blocks_until_resume(client: TestClient, invoke, adapter) -> None:
    _focus_notepad(adapter)
    r = client.post("/v1/stop")
    assert r.json()["type"] == "stopped" and r.json()["payload"]["state"] == "stopped"
    assert ("release_all", None) in adapter.calls
    r = invoke("keyboard_type", {"text": "should not type"})
    assert r.status_code == 423 and code(r) == "AGENT_STOPPED"
    assert not [c for c in adapter.calls if c[0] == "type_text"]
    # Observation is also blocked while stopped (everything goes through the executor).
    assert code(invoke("get_active_window")) == "AGENT_STOPPED"
    assert client.post("/v1/resume").status_code == 404  # resume needs an envelope
    r = client.post("/v1/commands", json=envelope("resume"))
    assert r.json()["payload"]["state"] == "ready"
    assert invoke("keyboard_type", {"text": "ok"}).status_code == 200


def test_stop_via_command_ignores_freshness(client: TestClient) -> None:
    env = envelope("emergency_stop", issued_offset_s=-3600)
    r = client.post("/v1/commands", json=env)
    assert r.status_code == 200 and r.json()["type"] == "stopped"
    # And a duplicated stop is still fine.
    assert client.post("/v1/commands", json=env).json()["type"] == "stopped"


def test_stop_mid_action_aborts(state: AgentState, client: TestClient, adapter, kill) -> None:
    _focus_notepad(adapter)
    original = adapter.type_text

    def slow_type(text: str) -> None:
        kill.trip("test")  # simulate stop arriving while typing
        original(text)

    adapter.type_text = slow_type  # type: ignore[method-assign]
    r = client.post(
        "/v1/commands", json=envelope(payload={"tool": "keyboard_type", "args": {"text": "abc"}})
    )
    assert code(r) == "AGENT_STOPPED"


def test_tool_timeout_latches_stop(state: AgentState, client: TestClient, adapter) -> None:
    import time

    state.executor.timeout_s = 0.05
    _focus_notepad(adapter)
    adapter.type_text = lambda text: time.sleep(0.3)  # type: ignore[method-assign]
    r = client.post(
        "/v1/commands", json=envelope(payload={"tool": "keyboard_type", "args": {"text": "abc"}})
    )
    assert code(r) == "TOOL_TIMEOUT"
    assert client.get("/v1/status").json()["payload"]["state"] == "stopped"


# --- audit ------------------------------------------------------------------


def test_audit_log_has_no_sensitive_payload(invoke, adapter, audit) -> None:
    _focus_notepad(adapter)
    invoke("keyboard_type", {"text": "my secret note"})
    invoke("capture_screenshot")
    invoke("keyboard_press", {"key": "enter"})
    content = audit.path.read_text(encoding="utf-8")
    assert "my secret note" not in content
    assert TOKEN not in content
    assert "image_base64" not in content and "iVBOR" not in content
    lines = [json.loads(line) for line in content.splitlines()]
    typed = next(r for r in lines if r.get("tool") == "keyboard_type")
    assert typed["args"]["text"] == {"redacted": True, "len": 14}
    assert typed["outcome"] == "ok" and typed["decision"] == "allow"
    enter = next(r for r in lines if r.get("tool") == "keyboard_press")
    assert enter["error_code"] == "APPROVAL_REQUIRED" and enter["approval"] == "required"


def test_event_ring_buffer_drops_screenshots(state: AgentState, invoke) -> None:
    # Command responses (screenshots included) are never kept for replay.
    invoke("capture_screenshot")
    assert not any(e["type"] == "tool_result" for e in state.events)
    state.publish("screenshot", {"image_base64": "AAAA", "width": 1})
    assert "image_base64" not in state.events[-1]["payload"]


# --- security review follow-ups (M1-M3, L1-L6) and QA gaps -------------------


def test_stop_and_resume_require_token(state: AgentState) -> None:
    c = TestClient(create_app(state), base_url=f"http://127.0.0.1:{PORT}")
    assert c.post("/v1/stop").status_code == 401
    assert c.post("/v1/commands", json=envelope("resume")).status_code == 401
    assert state.executor.kill.tripped is False


def test_no_token_and_wrong_token_look_identical(state: AgentState) -> None:
    c = TestClient(create_app(state), base_url=f"http://127.0.0.1:{PORT}")
    a = c.get("/v1/status").json()["payload"]
    b = c.get("/v1/status", headers={"Authorization": "Bearer nope"}).json()["payload"]
    assert a == b


def test_preauth_errors_not_kept_and_auth_failures_audited(state: AgentState, audit) -> None:
    c = TestClient(create_app(state), base_url=f"http://127.0.0.1:{PORT}")
    for _ in range(5):
        c.get("/v1/status")
        c.get("/v1/status", headers={"Origin": "https://x"})
    assert len(state.events) == 0
    assert sum(1 for r in audit.records if r["event"] == "auth_failed") == 5


def test_commands_require_json_content_type(client: TestClient) -> None:
    r = client.post(
        "/v1/commands",
        content=json.dumps(envelope("status.get")),
        headers={"Content-Type": "text/plain"},
    )
    assert code(r) == "INVALID_ENVELOPE"


def test_unvalidated_args_never_audited(invoke, adapter, audit) -> None:
    _focus_notepad(adapter)
    invoke("keyboard_type", {"text": ["MySecretPassword"]})
    invoke("keyboard_type", {"text": "x", "password": "SuperSecret123"})
    content = audit.path.read_text(encoding="utf-8")
    assert "MySecretPassword" not in content and "SuperSecret123" not in content
    rec = [json.loads(line) for line in content.splitlines()][-1]
    assert rec["arg_keys"] == ["password", "text"] and "args" not in rec


def test_input_refused_without_foreground_window(invoke, adapter) -> None:
    adapter.foreground = None
    assert code(invoke("keyboard_type", {"text": "hi"})) == "FOCUS_MISMATCH"
    assert code(invoke("mouse_click", {"x": 10, "y": 10})) == "FOCUS_MISMATCH"
    assert not [c for c in adapter.calls if c[0] in ("type_text", "mouse_click")]


def test_resume_refused_while_timed_out_worker_alive(state, client, adapter) -> None:
    import threading
    import time

    release = threading.Event()
    state.executor.timeout_s = 0.05
    _focus_notepad(adapter)
    adapter.type_text = lambda text: release.wait(5)  # type: ignore[method-assign]
    r = client.post(
        "/v1/commands", json=envelope(payload={"tool": "keyboard_type", "args": {"text": "zombie"}})
    )
    assert code(r) == "TOOL_TIMEOUT"
    r = client.post("/v1/commands", json=envelope("resume"))
    assert code(r) == "BUSY"
    assert client.get("/v1/status").json()["payload"]["state"] == "stopped"
    release.set()
    deadline = time.monotonic() + 5
    while state.executor.active_workers and time.monotonic() < deadline:
        time.sleep(0.01)
    assert client.post("/v1/commands", json=envelope("resume")).json()["type"] == "resumed"


def test_unexpected_adapter_exception_is_generic_internal(invoke, adapter) -> None:
    _focus_notepad(adapter)

    def boom(text: str) -> None:
        raise ValueError("secret detail C:/Users/me")

    adapter.type_text = boom  # type: ignore[method-assign]
    r = invoke("keyboard_type", {"text": "hi"})
    assert r.status_code == 500 and code(r) == "INTERNAL" and "secret detail" not in r.text


def test_replayed_request_reaches_adapter_once(client: TestClient, adapter) -> None:
    _focus_notepad(adapter)
    env = envelope(payload={"tool": "keyboard_type", "args": {"text": "once"}})
    client.post("/v1/commands", json=env)
    client.post("/v1/commands", json=env)
    assert [c for c in adapter.calls if c[0] == "type_text"] == [("type_text", "once")]


def test_bangla_text_reaches_adapter_exactly(invoke, adapter) -> None:
    _focus_notepad(adapter)
    text = "আমি বাংলা লিখছি, ami bhalo achi ক্ষ্ম র\u200d্যাব"
    assert invoke("keyboard_type", {"text": text}).status_code == 200
    assert ("type_text", text) in adapter.calls


def test_edge_coordinates(invoke, adapter) -> None:
    _focus_notepad(adapter)
    assert invoke("mouse_move", {"x": 1919, "y": 1079}).status_code == 200
    assert code(invoke("mouse_move", {"x": 1920, "y": 0})) == "OUT_OF_BOUNDS"
    assert invoke("mouse_move", {"x": -1280, "y": 0}).status_code == 200
    assert code(invoke("mouse_move", {"x": True, "y": 0})) == "INVALID_ARGS"


def test_open_url_in_allowlisted_browser_only(invoke, adapter) -> None:
    r = invoke("open_url", {"app": "edge", "url": "https://www.google.com/search?q=jarvis"})
    assert r.status_code == 200, r.json()
    assert ("launch", (adapter.calls[0][1][0], "https://www.google.com/search?q=jarvis")) in (
        adapter.calls
    )
    assert code(invoke("open_url", {"app": "notepad", "url": "https://x.com"})) == "APP_NOT_ALLOWED"


def test_a_new_window_is_waited_for_when_one_is_open_already(invoke, adapter, monkeypatch) -> None:
    """Otherwise JARVIS types into the letter that was open, not into the new one."""
    old = adapter.add_window("notepad.exe", "My letter", image_path=_notepad(adapter)).hwnd
    launch = adapter.launch

    def slow(exe: Any, url: str | None = None) -> int:
        threading.Timer(0.15, launch, (exe, url)).start()
        return 1

    monkeypatch.setattr(adapter, "launch", slow)
    result = invoke("open_application", {"app": "notepad"}).json()["payload"]["result"]
    assert result["new_window"] and result["focused"]["hwnd"] != old


def test_an_app_that_has_only_one_window_is_brought_to_the_front(
    invoke, adapter, monkeypatch
) -> None:
    old = adapter.add_window("notepad.exe", "My letter", image_path=_notepad(adapter)).hwnd
    monkeypatch.setattr(adapter, "launch", lambda _exe, _url=None: 1)
    result = invoke("open_application", {"app": "notepad"}).json()["payload"]["result"]
    assert not result["new_window"] and result["focused"]["hwnd"] == old


def _notepad(adapter: Any) -> str:
    return str(Path(adapter.image_root).parent / "Windows" / "System32" / "notepad.exe")


def test_uptime_does_not_follow_the_clock_of_the_pc(
    state: AgentState, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    from jarvis_desktop.api import app as app_module

    real = app_module.time
    monkeypatch.setattr(
        app_module,
        "time",
        SimpleNamespace(monotonic=real.monotonic, time=lambda: real.time() - 86_400),
    )
    assert 0 <= app_module.status_payload(state)["uptime_s"] < 3600
