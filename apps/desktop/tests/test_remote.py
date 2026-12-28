"""Mocked integration: Phase 3 pairing, device credentials, WebSocket,
transcription and remote-hostname handling (fake desktop, scripted model)."""

from __future__ import annotations

import contextlib
import time
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from conftest import PORT, TOKEN, envelope
from jarvis_desktop.ai.fake import ScriptedProvider
from jarvis_desktop.ai.models import Transcript
from jarvis_desktop.api.app import MAX_CONNECTIONS_PER_PRINCIPAL, AgentState, create_app
from jarvis_desktop.orchestration.executor import Executor
from jarvis_desktop.security.devices import CODE_ALPHABET, DeviceRegistry, PairingError
from jarvis_desktop.storage.database import Database

PUBLIC = "my-pc.tail1234.ts.net"
WS_URL = f"wss://{PUBLIC}/v1/ws"


@pytest.fixture
def provider() -> ScriptedProvider:
    return ScriptedProvider(
        transcript=Transcript(text="ক্রোম খোলো and search NestJS", language="mixed")
    )


@pytest.fixture
def rstate(executor: Executor, provider: ScriptedProvider) -> AgentState:
    return AgentState(
        token=TOKEN,
        port=PORT,
        executor=executor,
        provider_factory=lambda: provider,
        public_hostnames=(PUBLIC,),
        auth_failure_delay_s=0,
        settle_s=0,
    )


@pytest.fixture
def local(rstate: AgentState) -> Iterator[TestClient]:
    with TestClient(
        create_app(rstate),
        base_url=f"http://127.0.0.1:{PORT}",
        headers={"Authorization": f"Bearer {TOKEN}"},
    ) as c:
        yield c


def pair_device(local: TestClient, name: str = "Pixel 8") -> tuple[str, str]:
    code = local.post("/v1/pairing/start").json()["code"]
    phone = TestClient(local.app, base_url=f"https://{PUBLIC}")
    r = phone.post(
        "/v1/pair", json={"code": code.lower()[:4] + "-" + code[4:], "device_name": name}
    )
    assert r.status_code == 200, r.json()
    body = r.json()
    return body["device_id"], body["device_secret"]


@pytest.fixture
def phone(local: TestClient) -> Iterator[tuple[TestClient, str]]:
    device_id, secret = pair_device(local)
    with TestClient(
        local.app,
        base_url=f"https://{PUBLIC}",
        headers={"Authorization": f"Bearer {device_id}.{secret}"},
    ) as c:
        yield c, device_id


# --- pairing -----------------------------------------------------------------


def test_pairing_code_is_single_use_and_secret_hashed(local, rstate) -> None:
    code = local.post("/v1/pairing/start").json()["code"]
    assert len(code) == 8 and set(code) <= set(CODE_ALPHABET)
    anon = TestClient(local.app, base_url=f"http://127.0.0.1:{PORT}")
    r = anon.post("/v1/pair", json={"code": code, "device_name": "Phone"})
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    secret = r.json()["device_secret"]
    r2 = anon.post("/v1/pair", json={"code": code, "device_name": "Phone 2"})
    assert r2.status_code == 401 and r2.json()["payload"]["code"] == "PAIRING_FAILED"
    stored = rstate.db.execute("SELECT secret_hash FROM devices")[0]["secret_hash"]
    assert secret not in stored and len(stored) == 64


def test_pairing_start_is_local_only(phone) -> None:
    c, _ = phone
    r = c.post("/v1/pairing/start")
    assert r.status_code == 403
    assert c.get("/v1/devices").status_code == 403


def test_wrong_codes_burn_the_code() -> None:
    t = [0.0]
    reg = DeviceRegistry(Database(None), clock=lambda: t[0])
    code, _ = reg.start_pairing()
    for _ in range(5):
        with pytest.raises(PairingError):
            reg.pair("WRONGCOD", "x")
        t[0] += 15  # keep the attempt limiter happy
    with pytest.raises(PairingError):
        reg.pair(code, "x")  # invalidated after 5 wrong attempts


def test_code_expires() -> None:
    t = [0.0]
    reg = DeviceRegistry(Database(None), clock=lambda: t[0])
    code, ttl = reg.start_pairing()
    t[0] += ttl + 1
    with pytest.raises(PairingError):
        reg.pair(code, "x")


def test_pair_rate_limited() -> None:
    reg = DeviceRegistry(Database(None), clock=lambda: 0.0)
    reg.start_pairing()
    errors = []
    for _ in range(7):
        try:
            reg.pair("AAAAAAAA", "x")
        except PairingError as e:
            errors.append(str(e))
    assert errors[-1] == "too many pairing attempts"


def test_device_name_cleaned_not_rejected(local) -> None:
    # Emoji, curly quotes or markup in a phone name must not make pairing fail.
    code = local.post("/v1/pairing/start").json()["code"]
    anon = TestClient(local.app, base_url=f"http://127.0.0.1:{PORT}")
    r = anon.post("/v1/pair", json={"code": code, "device_name": "<script> Tamjid\u2019s 📱"})
    assert r.status_code == 200, r.text
    names = [d["name"] for d in local.get("/v1/devices").json()["devices"]]
    assert "script Tamjid's" in names


def test_clean_device_name() -> None:
    from jarvis_desktop.security.devices import DEVICE_NAME_RE, clean_device_name

    assert clean_device_name("📱📱") == "Phone"
    assert clean_device_name("  My   phone  ") == "My phone"
    assert len(clean_device_name("x" * 100)) == 40
    for raw in ("<b>", "a\nb", "Pixel 8 Pro", "ফোন"):
        assert DEVICE_NAME_RE.match(clean_device_name(raw))


# --- device auth ---------------------------------------------------------------


def test_device_can_use_api_and_is_named(phone) -> None:
    c, _device_id = phone
    st = c.get("/v1/status").json()
    assert st["payload"]["state"] == "ready"
    r = c.post("/v1/stop")
    assert r.json()["payload"]["stop_reason"] == "stop:api:Pixel 8"


@pytest.mark.parametrize("cred", ["abc.def", "0123456789abcdef.wrong", "nonsense", ""])
def test_bad_device_credentials(local, cred: str) -> None:
    c = TestClient(
        local.app, base_url=f"https://{PUBLIC}", headers={"Authorization": f"Bearer {cred}"}
    )
    assert c.get("/v1/status").status_code == 401


def test_revoked_device_rejected(local, phone) -> None:
    c, device_id = phone
    assert local.post(f"/v1/devices/{device_id}/revoke").status_code == 200
    assert c.get("/v1/status").status_code == 401
    devs = local.get("/v1/devices").json()["devices"]
    assert devs[0]["revoked_at"] is not None


def test_device_tool_invoke_is_manual_control(phone, adapter) -> None:
    c, _ = phone
    adapter.foreground = adapter.add_window("notepad.exe").hwnd
    r = c.post(
        "/v1/commands", json=envelope(payload={"tool": "keyboard_type", "args": {"text": "x"}})
    )
    assert r.json()["payload"]["code"] == "NOT_IN_CONTROL"


# --- transport: public hostname / origin ----------------------------------------------


def test_public_hostname_allowed_but_others_not(local) -> None:
    ok = TestClient(
        local.app, base_url=f"https://{PUBLIC}", headers={"Authorization": f"Bearer {TOKEN}"}
    )
    assert ok.get("/v1/status").status_code == 200
    bad = TestClient(
        local.app,
        base_url="https://evil.tail1234.ts.net",
        headers={"Authorization": f"Bearer {TOKEN}"},
    )
    assert bad.get("/v1/status").status_code == 421


@pytest.mark.parametrize(
    ("origin", "status"),
    [
        (f"https://{PUBLIC}", 200),
        ("https://evil.example", 403),
        ("null", 403),
        (f"https://{PUBLIC}.evil.example", 403),
        (f"http://127.0.0.1:{PORT}", 200),
    ],
)
def test_origin_rules(local, origin: str, status: int) -> None:
    assert local.get("/v1/status", headers={"Origin": origin}).status_code == status


# --- transcription ---------------------------------------------------------------


def test_transcribe(phone) -> None:
    c, _ = phone
    r = c.post("/v1/transcribe", content=b"\x00" * 1000, headers={"Content-Type": "audio/mp4"})
    assert r.status_code == 200
    assert r.json() == {"text": "ক্রোম খোলো and search NestJS", "language": "mixed"}


def test_transcribe_rejects_bad_input(phone) -> None:
    c, _ = phone
    r = c.post("/v1/transcribe", content=b"x", headers={"Content-Type": "text/plain"})
    assert r.status_code == 415
    r = c.post("/v1/transcribe", content=b"", headers={"Content-Type": "audio/mp4"})
    assert r.status_code == 422
    big = b"\x00" * (4 * 1024 * 1024 + 1)
    r = c.post("/v1/transcribe", content=big, headers={"Content-Type": "audio/mp4"})
    assert r.status_code == 413


def test_transcribe_requires_auth(local) -> None:
    anon = TestClient(local.app, base_url=f"http://127.0.0.1:{PORT}")
    r = anon.post("/v1/transcribe", content=b"x", headers={"Content-Type": "audio/mp4"})
    assert r.status_code == 401


# --- WebSocket ---------------------------------------------------------------------


def ws_headers(device_id: str, secret: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {device_id}.{secret}", "Origin": f"https://{PUBLIC}"}


def recv_until(ws: Any, type_: str, limit: int = 20) -> dict[str, Any]:
    for _ in range(limit):
        msg = ws.receive_json()
        if msg["type"] == type_:
            return msg
    raise AssertionError(f"no {type_} event")


def test_ws_requires_auth_and_hello(local) -> None:
    anon = TestClient(local.app, base_url=f"https://{PUBLIC}")
    with pytest.raises(WebSocketDisconnect), anon.websocket_connect(WS_URL) as ws:
        ws.receive_json()
    evil = {"Authorization": f"Bearer {TOKEN}", "Origin": "https://evil.example"}
    with pytest.raises(WebSocketDisconnect), anon.websocket_connect(WS_URL, headers=evil) as ws:
        ws.receive_json()


def test_ws_session_commands_and_broadcast(local, rstate, provider, adapter) -> None:
    device_id, secret = pair_device(local)
    c = TestClient(local.app, base_url=f"https://{PUBLIC}")
    with c.websocket_connect(WS_URL, headers=ws_headers(device_id, secret)) as ws:
        ws.send_json({"type": "hello", "last_seq": None, "boot_id": None})
        hello = ws.receive_json()
        assert hello["type"] == "hello_ok" and hello["payload"]["control_owner"] == "ai"
        env = envelope("status.get")
        ws.send_json(env)
        resp = recv_until(ws, "status")
        assert resp["request_id"] == env["request_id"]
        # Replay over WS is rejected.
        ws.send_json(env)
        err = recv_until(ws, "error")
        assert err["payload"]["code"] == "DUPLICATE_REQUEST"
        # Take control; broadcast + response both arrive.
        ws.send_json(envelope("control.take"))
        changed = recv_until(ws, "control_changed")
        assert changed["payload"]["by"] == "Pixel 8"
        # Screen preview while in control.
        ws.send_json(envelope("screen.capture", {"max_width": 640}))
        shot = recv_until(ws, "screenshot")
        assert shot["payload"]["mime"] == "image/jpeg"
        # Emergency stop over WS.
        ws.send_json(envelope("emergency_stop"))
        assert recv_until(ws, "stopped")["payload"]["state"] == "stopped"


def test_a_phone_asks_for_the_ai_page_and_hears_when_ai_is_on(local, rstate) -> None:
    ai: list[ScriptedProvider] = []
    rstate.provider_factory = lambda: ai[0] if ai else None
    asked: list[bool] = []
    device_id, secret = pair_device(local)
    c = TestClient(local.app, base_url=f"https://{PUBLIC}")
    with c.websocket_connect(WS_URL, headers=ws_headers(device_id, secret)) as ws:
        ws.send_json({"type": "hello", "last_seq": None, "boot_id": None})
        hello = ws.receive_json()["payload"]
        assert (hello["planner"], hello["can_listen"]) == ("not_configured", False)

        # Without a window on the PC nobody could open the page: say so.
        ws.send_json(envelope("ai.setup"))
        assert recv_until(ws, "error")["payload"]["code"] == "PLANNER_UNAVAILABLE"

        rstate.open_ai_setup = lambda: asked.append(True)
        ws.send_json(envelope("ai.setup"))
        assert recv_until(ws, "status")["payload"]["planner"] == "not_configured"
        assert asked == [True]

        ai.append(ScriptedProvider())
        rstate.tell_status()  # from the window's thread, after a key was saved
        told = recv_until(ws, "status")["payload"]
        assert (told["planner"], told["can_listen"]) == ("configured", True)


@pytest.mark.parametrize("asks", [False, True])
def test_ws_task_events_stream(local, rstate, provider, adapter, monkeypatch, asks) -> None:
    from jarvis_desktop.ai.models import AgentDecision, ProposedAction
    from jarvis_desktop.orchestration.tasks import Task

    adapter.foreground = adapter.add_window("notepad.exe").hwnd
    provider.decisions = [
        AgentDecision(
            status="continue",
            summary="typing",
            action=ProposedAction(
                tool="keyboard_type", args_json='{"text": "hi"}', description="Type hi"
            ),
        ),
        AgentDecision(status="done", summary="done"),
    ]
    if asks:  # as a task of another AI program does
        monkeypatch.setattr(Task, "by_person", False)
    device_id, secret = pair_device(local)
    c = TestClient(local.app, base_url=f"https://{PUBLIC}")
    with c.websocket_connect(WS_URL, headers=ws_headers(device_id, secret)) as ws:
        ws.send_json({"type": "hello", "last_seq": None, "boot_id": None})
        ws.receive_json()
        ws.send_json(
            envelope("task.submit", {"instruction": "type hi", "source": "voice", "language": "en"})
        )
        seen = []
        for _ in range(40):
            msg = ws.receive_json()
            seen.append(msg["type"])
            if msg["type"] == "approval_requested":
                a = msg["payload"]["approval"]
                answer = {k: a[k] for k in ("approval_id", "step_hash")}
                ws.send_json(envelope("approval.respond", {**answer, "decision": "approve_task"}))
            if msg["type"] == "task_updated" and msg["payload"]["task"]["state"] == "completed":
                break
        # The OK is remembered with the phone it came from, and ends when that is lost.
        assert list(rstate.tasks.active.allowed.values()) == ([device_id] if asks else [])
        assert ("approval_requested" in seen) == asks
        assert "task_created" in seen and "step_updated" in seen
        assert seen[-1] == "task_updated"
    # The phone disconnected after completion: nothing to pause.
    assert rstate.tasks.active.state == "completed"


def test_ws_resume_replays_missed_events(local, rstate) -> None:
    device_id, secret = pair_device(local)
    c = TestClient(local.app, base_url=f"https://{PUBLIC}")
    before = rstate.seq
    rstate.publish("control_changed", {"owner": "ai", "by": "x"})
    with c.websocket_connect(WS_URL, headers=ws_headers(device_id, secret)) as ws:
        ws.send_json({"type": "hello", "last_seq": before, "boot_id": str(rstate.boot_id)})
        assert ws.receive_json()["type"] == "hello_ok"
        replayed = ws.receive_json()
        assert replayed["type"] == "control_changed" and replayed["seq"] == before + 1
    with c.websocket_connect(WS_URL, headers=ws_headers(device_id, secret)) as ws:
        ws.send_json(
            {"type": "hello", "last_seq": 1, "boot_id": "00000000-0000-0000-0000-000000000000"}
        )
        ws.receive_json()
        assert ws.receive_json()["type"] == "resync_required"


def test_ws_closed_on_revoke(local, rstate) -> None:
    device_id, secret = pair_device(local)
    c = TestClient(local.app, base_url=f"https://{PUBLIC}")
    with c.websocket_connect(WS_URL, headers=ws_headers(device_id, secret)) as ws:
        ws.send_json({"type": "hello"})
        ws.receive_json()
        local.post(f"/v1/devices/{device_id}/revoke")
        with pytest.raises(WebSocketDisconnect):
            for _ in range(5):
                ws.receive_json()


def test_revoke_closes_even_a_backlogged_socket(local, rstate) -> None:
    device_id, secret = pair_device(local)
    c = TestClient(local.app, base_url=f"https://{PUBLIC}")
    with c.websocket_connect(WS_URL, headers=ws_headers(device_id, secret)) as ws:
        ws.send_json({"type": "hello"})
        ws.receive_json()
        conn = next(iter(rstate.hub.connections))
        for _ in range(600):  # overflow the per-connection queue
            conn.offer({"type": "heartbeat"})
        local.post(f"/v1/devices/{device_id}/revoke")
        assert conn not in rstate.hub.connections
        with pytest.raises(WebSocketDisconnect):
            for _ in range(700):
                ws.receive_json()


def test_a_phone_removed_before_its_hello_hears_nothing(local, rstate) -> None:
    device_id, secret = pair_device(local)
    c = TestClient(local.app, base_url=f"https://{PUBLIC}")
    with c.websocket_connect(WS_URL, headers=ws_headers(device_id, secret)) as ws:
        local.post(f"/v1/devices/{device_id}/revoke")
        ws.send_json({"type": "hello"})
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()
    assert not rstate.hub.connections


def test_the_newest_connection_replaces_the_oldest(local, rstate) -> None:
    # A page that was reloaded, or a phone that changed networks, leaves dead ones behind.
    device_id, secret = pair_device(local)
    c = TestClient(local.app, base_url=f"https://{PUBLIC}")
    h = ws_headers(device_id, secret)
    most = MAX_CONNECTIONS_PER_PRINCIPAL
    with contextlib.ExitStack() as stack:
        socks = [
            stack.enter_context(c.websocket_connect(WS_URL, headers=h)) for _ in range(most + 1)
        ]
        first = None
        for ws in socks:
            ws.send_json({"type": "hello"})
            assert ws.receive_json()["type"] == "hello_ok"
            first = first or next(iter(rstate.hub.connections))
        assert len(rstate.hub.connections) == most and first not in rstate.hub.connections
        with pytest.raises(WebSocketDisconnect):
            for _ in range(5):
                socks[0].receive_json()
        rstate.publish("control_changed", {"owner": "ai", "by": "x"})
        assert socks[-1].receive_json()["type"] == "control_changed"
        # The phone is still there: nothing that depends on it was ended.
        assert rstate.hub.device_connected(device_id)


def test_deeply_nested_json_is_rejected_cleanly(local) -> None:
    deep = "[" * 100000 + "]" * 100000
    r = local.post("/v1/commands", content=deep, headers={"Content-Type": "application/json"})
    assert r.status_code in (400, 413)


def test_host_header_case_insensitive(local) -> None:
    c = TestClient(
        local.app,
        base_url=f"https://{PUBLIC.upper()}",
        headers={"Authorization": f"Bearer {TOKEN}"},
    )
    assert c.get("/v1/status").status_code == 200


def test_control_held_by_another_client_blocks_tasks_until_released(phone, local, rstate) -> None:
    c, device_id = phone
    assert c.post("/v1/commands", json=envelope("control.take")).status_code == 200
    r = local.post(
        "/v1/commands", json=envelope("task.submit", {"instruction": "x", "source": "text"})
    )
    assert r.json()["payload"]["code"] == "CONTROL_HELD_BY_HUMAN"
    assert rstate.executor.control.owner == "human"
    # Removing the phone that holds control must not leave the AI locked out.
    assert local.post(f"/v1/devices/{device_id}/revoke").status_code == 200
    assert rstate.executor.control.owner == "ai"


def test_a_refused_task_does_not_take_control_away(phone, rstate) -> None:
    c, _ = phone
    submit = {"instruction": "x", "source": "text"}
    assert c.post("/v1/commands", json=envelope("control.take")).status_code == 200
    rstate.executor.trip("test")
    r = c.post("/v1/commands", json=envelope("task.submit", submit))
    assert r.json()["payload"]["code"] == "AGENT_STOPPED"
    assert rstate.executor.control.owner == "human"
    rstate.executor.kill.reset()
    r = c.post("/v1/commands", json=envelope("task.submit", submit))
    assert r.json()["type"] == "task_created"
    assert rstate.executor.control.owner == "ai"


def test_live_screen_rate_allows_four_per_second(phone) -> None:
    c, _ = phone
    codes = [
        c.post(
            "/v1/commands", json=envelope("screen.capture", {"monitor": 0, "max_width": 640})
        ).status_code
        for _ in range(8)
    ]
    assert codes == [200] * 8


def test_failed_transcription_is_reported_and_audited(phone, rstate, provider, monkeypatch) -> None:
    from jarvis_desktop.ai.provider import ProviderError

    async def fail(_audio: bytes, _mime: str, _language: str | None) -> Transcript:
        raise ProviderError("Gemini is overloaded right now", retryable=True)

    monkeypatch.setattr(provider, "transcribe", fail)
    c, _ = phone
    r = c.post("/v1/transcribe", content=b"abc", headers={"Content-Type": "audio/mp4"})
    assert r.status_code == 502 and "overloaded" in r.json()["payload"]["message"]
    assert rstate.executor.audit.records[-1]["event"] == "transcribe_failed"


def test_the_bar_knows_that_a_phone_listens(local, rstate) -> None:
    device_id, secret = pair_device(local)
    c = TestClient(local.app, base_url=f"https://{PUBLIC}")
    with c.websocket_connect(WS_URL, headers=ws_headers(device_id, secret)) as ws:
        ws.send_json({"type": "hello", "last_seq": None, "boot_id": None})
        assert ws.receive_json()["payload"]["voice"] is None
        for said, shown in (("listening", "listening"), ("thinking", "thinking"), ("off", None)):
            ws.send_json(envelope("voice.state", {"state": said}))
            assert recv_until(ws, "status")["payload"]["voice"] == shown
        ws.send_json(envelope("voice.state", {"state": "singing"}))
        assert recv_until(ws, "error")["payload"]["code"] == "INVALID_ENVELOPE"
        ws.send_json(envelope("voice.state", {"state": "listening"}))
        recv_until(ws, "status")
    for _ in range(50):  # gone without a word: nobody listens any more
        if rstate.voice is None:
            break
        time.sleep(0.05)
    assert rstate.voice is None


def test_a_silent_phone_is_not_believed_for_ever(rstate, monkeypatch) -> None:
    rstate.set_voice("phone", "listening")
    assert rstate.voice == "listening"
    later = time.monotonic() + 121
    monkeypatch.setattr("jarvis_desktop.api.app.time.monotonic", lambda: later)
    assert rstate.voice is None


SUBMIT = {"instruction": "x", "source": "text"}


def test_every_phone_hears_that_jarvis_goes_on(local, rstate) -> None:
    device_id, secret = pair_device(local)
    c = TestClient(local.app, base_url=f"https://{PUBLIC}")
    rstate.executor.trip("test")
    with c.websocket_connect(WS_URL, headers=ws_headers(device_id, secret)) as ws:
        ws.send_json({"type": "hello"})
        assert ws.receive_json()["payload"]["state"] == "stopped"
        assert local.post("/v1/commands", json=envelope("resume")).status_code == 200
        local.post("/v1/commands", json=envelope("control.take"))  # so that something comes
        told = ws.receive_json()
        assert (told["type"], told["request_id"]) == ("resumed", None)
        assert told["payload"]["state"] == "ready"


def test_every_phone_hears_that_a_hanging_step_stopped_jarvis(local, rstate, monkeypatch) -> None:
    device_id, secret = pair_device(local)
    c = TestClient(local.app, base_url=f"https://{PUBLIC}")
    rstate.executor.timeout_s = 0.05
    adapter = rstate.executor.ctx.adapter
    monkeypatch.setattr(adapter, "list_windows", lambda: time.sleep(0.3) or [])
    with c.websocket_connect(WS_URL, headers=ws_headers(device_id, secret)) as ws:
        ws.send_json({"type": "hello"})
        ws.receive_json()
        r = local.post("/v1/commands", json=envelope(payload={"tool": "list_open_windows"}))
        assert r.json()["payload"]["code"] == "TOOL_TIMEOUT"
        local.post("/v1/commands", json=envelope("control.take"))
        told = ws.receive_json()
        assert told["type"] == "stopped" and told["payload"]["stop_reason"] == "tool_timeout"


def test_after_a_reconnect_the_open_question_is_complete(local, rstate, provider, adapter) -> None:
    from jarvis_desktop.ai.models import AgentDecision, ProposedAction

    adapter.foreground = adapter.add_window("notepad.exe").hwnd
    action = ProposedAction(tool="keyboard_type", args_json='{"text": "hello"}', description="Type")
    provider.decisions = [AgentDecision(status="continue", action=action)]
    before = rstate.seq
    local.post("/v1/commands", json=envelope("task.submit", SUBMIT))
    end = time.monotonic() + 5
    while not rstate.approvals.pending():
        assert time.monotonic() < end
        time.sleep(0.01)
    device_id, secret = pair_device(local)
    c = TestClient(local.app, base_url=f"https://{PUBLIC}")
    with c.websocket_connect(WS_URL, headers=ws_headers(device_id, secret)) as ws:
        ws.send_json({"type": "hello", "last_seq": before, "boot_id": str(rstate.boot_id)})
        (asked,) = ws.receive_json()["payload"]["pending_approvals"]
        assert asked["args"] == {"text": "hello"}
        local.post("/v1/commands", json=envelope("control.take"))  # comes after the replay
        came = []
        while not came or came[-1]["type"] != "control_changed":
            came.append(ws.receive_json())
        # What is replayed has no texts and no picture: it must not replace the question.
        assert "task_created" in [m["type"] for m in came]
        assert "approval_requested" not in [m["type"] for m in came]


def test_nothing_is_lost_while_the_greeting_is_sent(local, rstate, monkeypatch) -> None:
    from starlette.websockets import WebSocket

    send = WebSocket.send_json

    async def during(self: WebSocket, data: Any, mode: str = "text") -> None:
        if data["type"] == "hello_ok":
            rstate.publish("control_changed", {"owner": "ai", "by": "in between"})
        await send(self, data, mode)

    monkeypatch.setattr(WebSocket, "send_json", during)
    device_id, secret = pair_device(local)
    c = TestClient(local.app, base_url=f"https://{PUBLIC}")
    with c.websocket_connect(WS_URL, headers=ws_headers(device_id, secret)) as ws:
        ws.send_json({"type": "hello"})
        assert ws.receive_json()["type"] == "hello_ok"
        rstate.tell_status()
        assert ws.receive_json()["type"] == "control_changed"


def test_a_phone_that_is_gone_does_not_keep_control(local, rstate) -> None:
    device_id, secret = pair_device(local)
    c = TestClient(local.app, base_url=f"https://{PUBLIC}")
    with c.websocket_connect(WS_URL, headers=ws_headers(device_id, secret)) as ws:
        ws.send_json({"type": "hello"})
        ws.receive_json()
        ws.send_json(envelope("control.take"))
        recv_until(ws, "control_changed")
        r = local.post("/v1/commands", json=envelope("task.submit", SUBMIT))
        assert r.json()["payload"]["code"] == "CONTROL_HELD_BY_HUMAN"  # it is still there
    r = local.post("/v1/commands", json=envelope("task.submit", SUBMIT))
    assert r.json()["type"] == "task_created"
    assert rstate.executor.control.owner == "ai"


def test_ws_answers_a_frame_that_is_not_text(local) -> None:
    device_id, secret = pair_device(local)
    c = TestClient(local.app, base_url=f"https://{PUBLIC}")
    with c.websocket_connect(WS_URL, headers=ws_headers(device_id, secret)) as ws:
        ws.send_json({"type": "hello", "last_seq": None})
        assert ws.receive_json()["type"] == "hello_ok"
        ws.send_bytes(b"\x00\x01")
        assert recv_until(ws, "error")["payload"]["code"] == "INVALID_ENVELOPE"
        ws.send_json(envelope("status.get"))
        recv_until(ws, "status")


def test_stop_works_when_nothing_can_be_saved(phone, rstate: AgentState) -> None:
    """The disk is full, or another program has the database open."""
    c, _device = phone
    rstate.db.execute("PRAGMA query_only=ON")  # type: ignore[union-attr]
    assert c.post("/v1/stop").status_code == 200
    assert rstate.executor.kill.tripped


def test_a_refused_command_is_told_only_to_who_sent_it(phone, rstate: AgentState) -> None:
    """Not to every phone that connects again later."""
    c, _device = phone
    assert c.post("/v1/commands", json=envelope("task.cancel", {"task_id": "x"})).status_code != 200
    assert [e for e in rstate.events if e["type"] == "error"] == []
