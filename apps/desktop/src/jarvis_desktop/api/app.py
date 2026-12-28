"""Agent API: HTTP + WebSocket, loopback-only.

Request pipeline: Host/Origin check -> credential (local token or paired
device) -> size/content-type -> envelope schema -> freshness/replay ->
dispatch. Every desktop action then goes through the Executor (validation +
policy + guards). The phone reaches this API only through the
end-to-end encrypted channel of jarvis_desktop.link, which forwards to 127.0.0.1.
"""

from __future__ import annotations

import asyncio
import base64
import collections
import contextlib
import json
import logging
import sys
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, cast

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from jarvis_desktop import __version__
from jarvis_desktop.ai.provider import AgentProvider, ProviderError
from jarvis_desktop.api.webapp import WebApp
from jarvis_desktop.languages import english_name
from jarvis_desktop.orchestration.approvals import ApprovalManager
from jarvis_desktop.orchestration.executor import Executor, Origin
from jarvis_desktop.orchestration.simple import for_phone
from jarvis_desktop.orchestration.tasks import TaskManager, screenshot_payload
from jarvis_desktop.protocol.envelopes import (
    HTTP_STATUS,
    PROTOCOL_VERSION,
    ApprovalRespondPayload,
    CommandEnvelope,
    EmptyPayload,
    ErrorCode,
    EventEnvelope,
    EventType,
    ManualInputPayload,
    RoutineRefPayload,
    RoutineSavePayload,
    ScreenCapturePayload,
    TaskAnswerPayload,
    TaskRefPayload,
    TaskSayPayload,
    TaskSubmitPayload,
    ToolInvokePayload,
    VoiceStatePayload,
)
from jarvis_desktop.security.auth import token_matches
from jarvis_desktop.security.devices import LOCAL, DeviceRegistry, PairingError, Principal
from jarvis_desktop.security.ratelimit import TokenBucket
from jarvis_desktop.security.replay import FreshnessError, ReplayGuard
from jarvis_desktop.storage.audit import redact_args
from jarvis_desktop.storage.database import Database
from jarvis_desktop.tools.live import LiveScreen
from jarvis_desktop.tools.registry import TOOLS, ToolError

log = logging.getLogger(__name__)

MAX_BODY_BYTES = 64 * 1024
MAX_AUDIO_BYTES = 4 * 1024 * 1024
AUDIO_TYPES = frozenset(
    {
        "audio/mp4",
        "audio/m4a",
        "audio/x-m4a",
        "audio/aac",
        "audio/wav",
        "audio/x-wav",
        "audio/webm",
        "audio/ogg",
        "audio/mpeg",
    }
)
HEARTBEAT_S = 15.0
HELLO_TIMEOUT_S = 10.0
MAX_CONNECTIONS_PER_PRINCIPAL = 5


class PairRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=4, max_length=20)
    device_name: str = Field(min_length=1, max_length=40)


# --------------------------------------------------------------------------
# WebSocket fan-out
# --------------------------------------------------------------------------


@dataclass(eq=False)
class Connection:
    ws: WebSocket
    principal: Principal
    queue: asyncio.Queue[dict[str, Any] | None] = field(
        default_factory=lambda: asyncio.Queue(maxsize=500)
    )

    def offer(self, event: dict[str, Any] | None) -> None:
        try:
            self.queue.put_nowait(event)
        except asyncio.QueueFull:
            # Slow client: disconnect it (it reconnects and resyncs).
            self.close_soon(revoked=False)

    def close_soon(self, revoked: bool) -> None:
        """Drop anything queued and make the writer close the socket next."""
        while not self.queue.empty():
            self.queue.get_nowait()
        self.queue.put_nowait({"__close__": True} if revoked else None)


class Hub:
    def __init__(self) -> None:
        self.connections: dict[Connection, None] = {}  # in the order they came

    def broadcast(self, event: dict[str, Any]) -> None:
        for conn in list(self.connections):
            conn.offer(event)

    def device_connected(self, device_id: str) -> bool:
        return any(c.principal.device_id == device_id for c in self.connections)

    def close_device(self, device_id: str) -> None:
        for conn in list(self.connections):
            if conn.principal.device_id == device_id:
                self.connections.pop(conn, None)  # no further broadcasts
                conn.close_soon(revoked=True)

    def add(self, conn: Connection) -> None:
        """The newest is the live one: a page that was reloaded, or a phone that changed
        networks, leaves connections behind that look open for a while. So a device with
        too many loses its oldest."""
        self.connections[conn] = None
        same = [c for c in self.connections if c.principal == conn.principal]
        for old in same[:-MAX_CONNECTIONS_PER_PRINCIPAL]:
            del self.connections[old]
            old.close_soon(revoked=False)


# --------------------------------------------------------------------------
# State
# --------------------------------------------------------------------------


# A phone that goes silent without saying so is not believed for ever.
VOICE_SECONDS = {"listening": 120.0, "thinking": 45.0}


HANDED_OVER = "JARVIS is handed over to another phone"
FREE_COMMANDS = frozenset({"status.get", "emergency_stop", "control.release"})
PC_COMMANDS = frozenset(
    {"resume", "approval.respond", "task.cancel", "task.pause", "task.resume", "ai.setup"}
)


@dataclass
class AgentState:
    token: str
    port: int
    executor: Executor
    db: Database | None = None
    provider_factory: Callable[[], AgentProvider | None] = field(default=lambda: None)
    address: str = ""  # where the API listens, if not on 127.0.0.1
    public_hostnames: tuple[str, ...] = ()
    max_task_steps: int = 25
    send_screenshot: bool = True
    click_approval: str = "app"
    own_pages: frozenset[str] = frozenset()
    ai_url_allowlist: tuple[str, ...] = ("www.google.com", "google.com")
    approval_timeout_s: float = 120
    boot_time: datetime = field(default_factory=lambda: datetime.now(UTC))
    started: float = field(default_factory=time.monotonic)
    boot_id: uuid.UUID = field(default_factory=uuid.uuid4)
    seq: int = 0
    events: collections.deque[dict[str, Any]] = field(
        default_factory=lambda: collections.deque(maxlen=256)
    )
    auth_failures: TokenBucket = field(default_factory=lambda: TokenBucket(0.2, 10))
    screen_shots: TokenBucket = field(default_factory=lambda: TokenBucket(4, 8))
    transcribe_bucket: TokenBucket = field(default_factory=lambda: TokenBucket(0.5, 5))
    clock: Callable[[], datetime] = field(default=lambda: datetime.now(UTC))
    auth_failure_delay_s: float = 0.25
    settle_s: float = 0.4
    replay: ReplayGuard = field(init=False)
    devices: DeviceRegistry = field(init=False)
    approvals: ApprovalManager = field(init=False)
    tasks: TaskManager = field(init=False)
    hub: Hub = field(init=False)
    # Event loop serving the API; set at startup so OS threads (the global stop
    # hotkey) can hand work to it safely.
    loop: asyncio.AbstractEventLoop | None = field(default=None, init=False)
    # Opens the AI page of the JARVIS window, if there is one. Called from the event loop.
    open_ai_setup: Callable[[], None] | None = field(default=None, init=False)
    # Phones that listen or think right now, and until when that is believed.
    voices: dict[str, tuple[str, float]] = field(default_factory=dict, init=False)
    # The only phone that may use JARVIS now, if the PC was handed over to one.
    handed_to: Principal | None = field(default=None, init=False)
    # What each phone that watches the screen has seen of it.
    live: dict[str, LiveScreen] = field(default_factory=dict, init=False)

    def __post_init__(self) -> None:
        self.replay = ReplayGuard(self.boot_time)
        if self.db is None:
            self.db = Database(None)
        self.devices = DeviceRegistry(self.db)
        self.hub = Hub()
        self.approvals = ApprovalManager(self.publish, self.approval_timeout_s)
        self.tasks = TaskManager(
            self.executor,
            self.approvals,
            self.db,
            self.publish,
            self.provider_factory,
            max_steps=self.max_task_steps,
            send_screenshot=self.send_screenshot,
            click_approval=self.click_approval,
            url_allowlist=self.ai_url_allowlist,
            own_pages=self.own_pages,
            settle_s=self.settle_s,
        )

        self.executor.on_timeout = lambda: self.hub.broadcast(
            self.event("stopped", status_payload(self))
        )

    def set_voice(self, who: str, voice: str) -> None:
        self.voices.pop(who, None)
        if voice != "off":
            self.voices[who] = (voice, time.monotonic() + VOICE_SECONDS[voice])

    @property
    def voice(self) -> str | None:
        now = time.monotonic()
        said = [voice for voice, until in list(self.voices.values()) if until > now]
        return said[-1] if said else None

    def stop_from_thread(self, source: str) -> None:
        """Emergency stop requested from a non-async thread (e.g. a hotkey).

        Trips the kill switch at once (thread-safe), then lets the event loop
        cancel the task and notify phones.
        """
        self.executor.trip(f"stop:{source}")
        loop = self.loop
        if loop is not None and not loop.is_closed():
            loop.call_soon_threadsafe(do_stop, self, source, None)

    def tell_status(self) -> None:
        """Send the status to every phone, from any thread (e.g. after an AI key changed)."""
        loop = self.loop
        if loop is not None and not loop.is_closed():
            loop.call_soon_threadsafe(
                lambda: self.hub.broadcast(self.event("status", status_payload(self)))
            )

    # --- handover -------------------------------------------------------------
    def hand_over(self, device_id: str | None) -> bool:
        """Only this phone may use JARVIS, or everyone again (None). From any thread.
        False when there is no such phone: then nothing changes."""
        phone = None
        if device_id:
            found = [
                d
                for d in self.devices.list_devices()
                if d["device_id"] == device_id and d["revoked_at"] is None
            ]
            if not found:
                return False
            phone = Principal("device", device_id, str(found[0]["name"]))
        self.handed_to = phone  # counts at once; the rest follows in the thread of the API
        self.executor.audit.write("handover", device_id=device_id, name=phone and phone.name)
        loop = self.loop
        if loop is not None and not loop.is_closed():
            loop.call_soon_threadsafe(self._after_handover)
        return True

    def _after_handover(self) -> None:
        phone, control = self.handed_to, self.executor.control
        if phone is not None:
            if control.owner == "human" and control.device_id != phone.device_id:
                release_control(self, "this PC")
            for who in [w for w in self.voices if w != phone.device_id]:
                self.set_voice(who, "off")
        self.hub.broadcast(self.event("status", status_payload(self)))

    def refuse_others(self, principal: Principal, command: str) -> None:
        """After a handover only that phone uses JARVIS. Everyone may still stop it and see
        how it is; at the PC itself a person may also answer it and take it back."""
        phone = self.handed_to
        if phone is None or principal.device_id == phone.device_id:
            return
        free = FREE_COMMANDS if principal.kind == "device" else FREE_COMMANDS | PC_COMMANDS
        if command not in free:
            raise ToolError(ErrorCode.HANDED_OVER, HANDED_OVER)

    # --- hosts / origins ------------------------------------------------------
    def allowed_hosts(self) -> set[str]:
        hosts = {f"{h}:{self.port}" for h in ("127.0.0.1", "localhost", "[::1]")}
        if self.address:
            hosts.add(self.address)
        for name in self.public_hostnames:
            hosts |= {name, f"{name}:443"}
        return hosts

    def allowed_origins(self) -> set[str]:
        # Only our own origins (React Native's Android WebSocket adds an Origin
        # equal to the target). Any web page elsewhere is refused.
        origins = {f"http://{h}" for h in self.allowed_hosts() if h.endswith(f":{self.port}")}
        for name in self.public_hostnames:
            origins |= {f"https://{name}", f"https://{name}:443", f"wss://{name}"}
        return origins

    def check_transport(self, headers: Any) -> tuple[ErrorCode, str, int] | None:
        if headers.get("host", "").lower() not in self.allowed_hosts():
            return ErrorCode.FORBIDDEN, "invalid Host header", 421
        origin = headers.get("origin")
        if origin is not None and origin.lower().rstrip("/") not in self.allowed_origins():
            return ErrorCode.FORBIDDEN, "browser-originated requests are refused", 403
        return None

    def authenticate(self, authorization: str | None) -> Principal | None:
        if token_matches(self.token, authorization):
            return LOCAL
        if authorization:
            scheme, _, cred = authorization.partition(" ")
            if scheme.lower() == "bearer" and cred.strip():
                return self.devices.authenticate(cred.strip())
        return None

    # --- events ---------------------------------------------------------------
    def event(
        self,
        type_: EventType,
        payload: dict[str, Any],
        request_id: uuid.UUID | str | None = None,
        task_id: uuid.UUID | str | None = None,
        record: bool = False,
    ) -> dict[str, Any]:
        """Build an event. Only broadcast events are recorded (for reconnect
        replay); command responses go to the requester alone."""
        self.seq += 1
        env = EventEnvelope.model_validate(
            {
                "event_id": uuid.uuid4(),
                "seq": self.seq,
                "boot_id": self.boot_id,
                "ts": self.clock(),
                "type": type_,
                "request_id": request_id,
                "task_id": task_id,
                "payload": payload,
            }
        ).model_dump(mode="json")
        if record:
            self.events.append({**env, "payload": _redact_for_buffer(env["payload"])})
        return env

    def publish(self, type_: str, payload: dict[str, Any], task_id: str | None = None) -> None:
        """Asynchronous event to every connected client (task progress etc.)."""
        # The envelope model validates type_ against EventType at runtime.
        env = self.event(cast(EventType, type_), payload, None, task_id, record=True)
        self.hub.broadcast(env)


def _strip_images(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _strip_images(v) for k, v in value.items() if k != "image_base64"}
    return value


def _redact_for_buffer(payload: dict[str, Any]) -> dict[str, Any]:
    """The replay buffer never keeps images or approval arguments (which may
    contain the exact text to be sent)."""
    out = _strip_images(payload)
    approval = out.get("approval")
    if isinstance(approval, dict) and "args" in approval:
        out["approval"] = {
            **approval,
            "args": redact_args(approval.get("tool", ""), approval["args"]),
        }
    return dict(out)


def _err_event(
    state: AgentState,
    code: ErrorCode,
    message: str,
    request_id: Any = None,
    task_id: Any = None,
) -> dict[str, Any]:
    """Only for who asked: never kept for phones that connect again."""
    return state.event("error", {"code": code.value, "message": message}, request_id, task_id)


def _error(
    state: AgentState,
    code: ErrorCode,
    message: str,
    request_id: Any = None,
    task_id: Any = None,
    *,
    status: int | None = None,
) -> JSONResponse:
    body = _err_event(state, code, message, request_id, task_id)
    return JSONResponse(body, status_code=status or HTTP_STATUS[code])


# --------------------------------------------------------------------------
# Command dispatch (shared by HTTP and WebSocket)
# --------------------------------------------------------------------------


async def dispatch(state: AgentState, principal: Principal, raw: Any) -> tuple[int, dict[str, Any]]:
    """Validate and run one command envelope. Returns (http_status, event)."""
    if isinstance(raw, dict) and raw.get("protocol") not in (None, PROTOCOL_VERSION):
        code = ErrorCode.UNSUPPORTED_PROTOCOL
        return HTTP_STATUS[code], _err_event(state, code, "unsupported protocol version")
    try:
        cmd = CommandEnvelope.model_validate(raw)
    except RecursionError:
        code = ErrorCode.INVALID_ENVELOPE
        return HTTP_STATUS[code], _err_event(state, code, "envelope too deeply nested")
    except ValidationError as e:
        fields = ", ".join(
            ".".join(str(p) for p in err["loc"]) or "(root)"
            for err in e.errors(include_url=False, include_input=False)
        )
        code = ErrorCode.INVALID_ENVELOPE
        return HTTP_STATUS[code], _err_event(state, code, f"invalid fields: {fields}"[:300])

    rid, tid = cmd.request_id, cmd.task_id
    # Emergency stop is honoured before freshness checks: a late or duplicated
    # stop is still a stop. It can never *start* an action.
    if cmd.type == "emergency_stop":
        return 200, do_stop(state, f"command:{principal.name}", rid, tid)
    try:
        state.replay.check(str(rid), cmd.issued_at, cmd.expires_at, state.clock())
    except FreshnessError as e:
        code = ErrorCode(e.code)
        return HTTP_STATUS[code], _err_event(state, code, e.message, rid, tid)
    try:
        return 200, await _run_command(state, principal, cmd)
    except ToolError as e:
        return HTTP_STATUS[e.code], _err_event(state, e.code, e.message, rid, tid)
    except (ValidationError, RecursionError):
        code = ErrorCode.INVALID_ENVELOPE
        return HTTP_STATUS[code], _err_event(state, code, f"invalid {cmd.type} payload", rid, tid)
    except Exception:
        log.exception("command failed", extra={"fields": {"type": cmd.type}})
        code = ErrorCode.INTERNAL
        return HTTP_STATUS[code], _err_event(state, code, "internal error", rid, tid)


async def _run_command(
    state: AgentState, principal: Principal, cmd: CommandEnvelope
) -> dict[str, Any]:
    rid, tid = cmd.request_id, cmd.task_id
    ex = state.executor
    tasks = state.tasks
    t = cmd.type
    state.refuse_others(principal, t)

    if t == "status.get":
        return state.event("status", status_payload(state), rid, tid)
    if t == "resume":
        ex.resume()
        env = state.event("resumed", status_payload(state), rid, tid)
        state.hub.broadcast({**env, "request_id": None})
        return env

    if t in ("tool.invoke", "manual.input"):
        tool: str
        args: dict[str, Any]
        if t == "manual.input":
            manual = ManualInputPayload.model_validate(cmd.payload)
            tool, args = manual.tool, manual.args
        else:
            invoke = ToolInvokePayload.model_validate(cmd.payload)
            tool, args = invoke.tool, invoke.args
        origin: Origin = "local" if (principal.kind == "local" and t == "tool.invoke") else "human"
        result = await ex.invoke(tool, args, str(rid), origin=origin, actor=principal.name)
        return state.event("tool_result", {"tool": tool, "result": result}, rid, tid)

    if t == "task.submit":
        sub = TaskSubmitPayload.model_validate(cmd.payload)
        held = _hands_control_back(ex, principal)
        task = await tasks.submit(
            sub.instruction, sub.source, sub.language, principal.device_id, principal.name
        )
        if held:
            release_control(state, principal.name)
        return state.event("task_created", {"task": task.to_dict()}, rid, task.task_id)
    if t in ("task.cancel", "task.pause", "task.resume"):
        ref = TaskRefPayload.model_validate(cmd.payload)
        task_id = str(ref.task_id)
        if t == "task.cancel":
            task = tasks.cancel(task_id)
        elif t == "task.pause":
            task = tasks.pause(task_id, "paused", f"Paused by {principal.name}.")
        else:
            task = tasks.resume(task_id)
        ex.audit.write(t.replace(".", "_"), task_id=task_id, actor=principal.name)
        return state.event("task_updated", {"task": task.to_dict()}, rid, task_id)
    if t == "task.answer":
        ans = TaskAnswerPayload.model_validate(cmd.payload)
        task = tasks.answer(
            str(ans.task_id),
            ans.answer,
            principal.device_id,
            by_person=ans.source == "voice" or principal.device_id is not None,
        )
        return state.event("task_updated", {"task": task.to_dict()}, rid, str(ans.task_id))
    if t == "task.say":
        said_now = TaskSayPayload.model_validate(cmd.payload)
        task = tasks.say(str(said_now.task_id), said_now.text, principal.device_id)
        ex.audit.write(
            "task_say", task_id=task.task_id, actor=principal.name, text_len=len(said_now.text)
        )
        return state.event("task_updated", {"task": task.to_dict()}, rid, task.task_id)
    if t == "approval.respond":
        resp = ApprovalRespondPayload.model_validate(cmd.payload)
        if ex.control.owner == "human" and resp.decision != "reject":
            raise ToolError(
                ErrorCode.CONTROL_HELD_BY_HUMAN, "give control back before approving an AI step"
            )
        answered = state.approvals.respond(
            str(resp.approval_id),
            resp.decision,
            resp.step_hash,
            principal.name,
            principal.device_id,
        )
        ex.audit.write(
            "approval",
            approval_id=str(resp.approval_id),
            decision=resp.decision,
            scope=answered.scope["name"] if answered.scope else None,
            actor=principal.name,
        )
        decision = "rejected" if resp.decision == "reject" else "approved"
        return state.event(
            "approval_resolved",
            {"approval_id": str(resp.approval_id), "decision": decision},
            rid,
            tid,
        )

    if t == "control.take":
        ex.control.take(principal.name, principal.device_id)
        ex.ctx.adapter.release_all()
        tasks.on_control_taken(principal.name)
        ex.audit.write("control_take", actor=principal.name)
        payload = {"owner": "human", "by": principal.name}
        state.hub.broadcast(state.event("control_changed", payload))
        return state.event("control_changed", payload, rid, tid)
    if t == "control.release":
        return state.event("control_changed", release_control(state, principal.name), rid, tid)

    if t == "voice.state":
        said = VoiceStatePayload.model_validate(cmd.payload)
        state.set_voice(principal.device_id or principal.name, said.state)
        return state.event("status", status_payload(state), rid, tid)

    if t == "ai.setup":
        EmptyPayload.model_validate(cmd.payload)
        if state.open_ai_setup is None:
            raise ToolError(ErrorCode.PLANNER_UNAVAILABLE, "the JARVIS window is not open")
        state.open_ai_setup()
        return state.event("status", status_payload(state), rid, tid)

    if t == "routine.run":
        chosen = RoutineRefPayload.model_validate(cmd.payload)
        held = _hands_control_back(ex, principal)
        task = await tasks.run_routine(chosen.routine_id, principal.device_id, principal.name)
        if held:
            release_control(state, principal.name)
        return state.event("task_created", {"task": task.to_dict()}, rid, task.task_id)
    if t in ("routine.save", "routine.delete"):
        if t == "routine.save":
            save = RoutineSavePayload.model_validate(cmd.payload)
            routine_id = tasks.save_routine(str(save.task_id), save.name)
        else:
            routine_id = RoutineRefPayload.model_validate(cmd.payload).routine_id
            if not tasks.routines.delete(routine_id):
                raise ToolError(ErrorCode.INVALID_ARGS, "there is no routine with this number")
        ex.audit.write(t.replace(".", "_"), routine_id=routine_id, actor=principal.name)
        changed: dict[str, Any] = {"routines": tasks.routines.public()}
        state.publish("routines_changed", changed)
        return state.event("routines_changed", changed, rid, tid)

    if t == "screen.capture":
        cap = ScreenCapturePayload.model_validate(cmd.payload)
        adapter = ex.ctx.adapter
        if cap.monitor > len(adapter.monitors()):
            raise ToolError(ErrorCode.INVALID_ARGS, "no such monitor")
        if cap.after is not None:
            return state.event("screenshot", await _live(state, principal, cap), rid, tid)
        if not state.screen_shots.try_take():
            raise ToolError(ErrorCode.RATE_LIMITED, "too many screenshots")
        try:
            shot = await asyncio.to_thread(adapter.capture, cap.monitor, cap.max_width, "jpeg")
        except Exception:
            raise ToolError(ErrorCode.TOOL_FAILED, "screen capture failed") from None
        ex.audit.write("screen_view", actor=principal.name, width=shot.width)
        return state.event("screenshot", screenshot_payload(shot), rid, tid)

    raise ToolError(ErrorCode.UNKNOWN_COMMAND, "unsupported command")


async def _live(
    state: AgentState, principal: Principal, cap: ScreenCapturePayload
) -> dict[str, Any]:
    """The next picture for a phone that watches; {"same": True} when nothing changed."""
    live = state.live.setdefault(principal.device_id or principal.name, LiveScreen())
    if not cap.after:  # not each picture: the log would hold nothing else
        state.executor.audit.write("screen_view", actor=principal.name, live=True)
    try:
        found = await live.next(
            state.executor.ctx.adapter, cap.monitor, cap.max_width, cap.after or 0
        )
    except Exception:
        raise ToolError(ErrorCode.TOOL_FAILED, "screen capture failed") from None
    if found is None:
        return {"same": True}
    data = found.pop("data")
    return {**found, "image_base64": base64.b64encode(data).decode("ascii")}


def _hands_control_back(ex: Executor, principal: Principal) -> bool:
    """Whether a person has control now, which ends once this new task is accepted.

    The AI cannot act while a person has control, so the task would sit "paused" for
    ever. The person holding control asking for a task is handing control back, and a
    phone that is gone cannot do it itself; everyone else has to wait.
    """
    control = ex.control
    if control.owner != "human":
        return False
    if control.device_id != principal.device_id and not control.lost:
        raise ToolError(
            ErrorCode.CONTROL_HELD_BY_HUMAN,
            f"{control.by} has manual control; give it back to the AI first",
        )
    return True


def release_control(state: AgentState, by: str) -> dict[str, Any]:
    """Give input control back to the AI and tell every connected client."""
    ex = state.executor
    if ex.control.owner == "human":
        ex.ctx.adapter.release_all()
    ex.control.release()
    state.tasks.on_control_released()
    ex.audit.write("control_release", actor=by)
    payload = {"owner": "ai", "by": by}
    state.hub.broadcast(state.event("control_changed", payload))
    return payload


def do_stop(state: AgentState, source: str, rid: Any, tid: Any = None) -> dict[str, Any]:
    state.executor.trip(f"stop:{source}")
    state.tasks.on_emergency_stop()
    env = state.event("stopped", status_payload(state), rid, tid)
    state.hub.broadcast({**env, "request_id": None})
    return env


def status_payload(state: AgentState) -> dict[str, Any]:
    ex = state.executor
    kill = ex.kill
    active = state.tasks.active
    ai = state.provider_factory()
    return {
        "version": __version__,
        "platform": sys.platform,
        "adapter": ex.ctx.adapter.name,
        "state": "stopped" if kill.tripped else "ready",
        "stop_reason": kill.reason,
        "busy": ex.busy,
        "uptime_s": round(time.monotonic() - state.started),
        "tools": sorted(TOOLS),
        "apps": ex.ctx.apps.ids(),
        "control_owner": ex.control.owner,
        "control_by": ex.control.by,
        "voice": state.voice,
        "live_screen": True,  # screen.capture knows "after"
        "can_interrupt": True,  # task.say is known
        "all_keys": True,  # manual.input knows the Windows key and every combination
        "handed_to": (
            {"device_id": state.handed_to.device_id, "name": state.handed_to.name}
            if state.handed_to is not None
            else None
        ),
        "full_access": ex.full_access,  # the AI does not ask; only the PC changes it
        "planner": "configured" if ai is not None else "not_configured",
        "can_listen": ai is not None and getattr(ai, "can_listen", True),
        "active_task": active.to_dict() if active is not None else None,
        "pending_approvals": state.approvals.pending(),
    }


# --------------------------------------------------------------------------
# App
# --------------------------------------------------------------------------

PUBLIC_PATHS = ("/v1/healthz", "/v1/pair")
LOCAL_ONLY_PATHS = ("/v1/pairing/start", "/v1/devices", "/v1/memories")
WS_PROTOCOL = "jarvis.v1"
WS_AUTH_PREFIX = "jarvis.auth."


def ws_credential(headers: Any) -> tuple[str | None, str | None]:
    """(Authorization value, sub-protocol to accept) of a WebSocket request.

    A browser cannot set Authorization on a WebSocket, so it offers its credential
    as a sub-protocol: a header too, which unlike a URL is not kept in histories.
    """
    offered = [p.strip() for p in headers.get("sec-websocket-protocol", "").split(",")]
    if WS_PROTOCOL not in offered:
        return headers.get("authorization"), None
    credential = next((p for p in offered if p.startswith(WS_AUTH_PREFIX)), "")
    return f"Bearer {credential.removeprefix(WS_AUTH_PREFIX)}", WS_PROTOCOL


def create_app(state: AgentState, dev_mode: bool = False, web: WebApp | None = None) -> FastAPI:
    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI) -> Any:
        state.loop = asyncio.get_running_loop()
        try:
            yield
        finally:
            state.loop = None

    app = FastAPI(
        lifespan=lifespan,
        title="JARVIS desktop agent",
        version=__version__,
        docs_url="/docs" if dev_mode else None,
        redoc_url=None,
        openapi_url="/openapi.json" if dev_mode else None,
    )
    app.state.agent = state
    web = web or WebApp()

    @app.middleware("http")
    async def guard(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        bad = state.check_transport(request.headers)
        if bad is not None:
            code, message, status = bad
            return _error(state, code, message, status=status)
        path = request.url.path
        if web.handles(request.method, path):
            return web.respond(path, request.headers["host"].lower())
        if path in PUBLIC_PATHS or (dev_mode and path in ("/docs", "/openapi.json")):
            return await call_next(request)
        principal = state.authenticate(request.headers.get("authorization"))
        if principal is None:
            await asyncio.sleep(state.auth_failure_delay_s)  # slows guessing
            state.executor.audit.write("auth_failed", path=path[:64])
            if not state.auth_failures.try_take():
                return _error(state, ErrorCode.RATE_LIMITED, "too many failed authentications")
            return _error(state, ErrorCode.UNAUTHORIZED, "missing or invalid bearer token")
        if path.startswith(LOCAL_ONLY_PATHS) and principal.kind != "local":
            return _error(state, ErrorCode.FORBIDDEN, "only available on the PC itself")
        request.state.principal = principal
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    async def read_body(request: Request, limit: int) -> bytes | None:
        declared = request.headers.get("content-length")
        if declared is not None and (not declared.isdigit() or int(declared) > limit):
            return None
        chunks: list[bytes] = []
        size = 0
        async for chunk in request.stream():
            size += len(chunk)
            if size > limit:
                return None
            chunks.append(chunk)
        return b"".join(chunks)

    def content_type(request: Request) -> str:
        return request.headers.get("content-type", "").split(";")[0].strip().lower()

    def spoken_language(request: Request) -> str | None:
        """The one the user chose, from "audio/mp4; language=es". It is not in the address,
        because a PC with an older JARVIS would refuse that."""
        for part in request.headers.get("content-type", "").split(";")[1:]:
            name, _, value = part.strip().partition("=")
            if name.lower() == "language" and english_name(value):
                return value
        return None

    @app.get("/v1/healthz")
    async def healthz() -> dict[str, Any]:
        return {"ok": True, "app": "JARVIS"}  # so that a second start knows who has the port

    @app.get("/v1/status")
    async def status() -> dict[str, Any]:
        return state.event("status", status_payload(state))

    @app.get("/v1/tools")
    async def tools() -> dict[str, Any]:
        return {
            "tools": [
                {
                    "name": s.name,
                    "description": s.description,
                    "args_schema": s.args_model.model_json_schema(),
                }
                for s in TOOLS.values()
            ]
        }

    @app.post("/v1/stop")
    async def stop(request: Request) -> dict[str, Any]:
        return do_stop(state, f"api:{request.state.principal.name}", None)

    @app.post("/v1/commands")
    async def commands(request: Request) -> Response:
        if content_type(request) != "application/json":
            return _error(
                state, ErrorCode.INVALID_ENVELOPE, "Content-Type must be application/json"
            )
        body = await read_body(request, MAX_BODY_BYTES)
        if body is None:
            return _error(state, ErrorCode.PAYLOAD_TOO_LARGE, "body too large")
        try:
            raw = json.loads(body)
        except (ValueError, UnicodeDecodeError, RecursionError):
            return _error(state, ErrorCode.INVALID_ENVELOPE, "body is not valid JSON")
        status_code, event = await dispatch(state, request.state.principal, raw)
        return JSONResponse(event, status_code=status_code)

    @app.get("/v1/tasks")
    async def task_history(limit: int = 20) -> dict[str, Any]:
        return {"tasks": state.tasks.history(max(1, min(limit, 100)))}

    @app.get("/v1/routines")
    async def routines() -> dict[str, Any]:
        return {"routines": state.tasks.routines.public()}

    @app.get("/v1/simple")
    async def simple() -> dict[str, Any]:
        return for_phone(state.tasks.simple_names())

    @app.get("/v1/approvals")
    async def approvals() -> dict[str, Any]:
        return {"approvals": state.approvals.pending()}

    # --- pairing / devices -----------------------------------------------------
    @app.post("/v1/pairing/start")
    async def pairing_start() -> dict[str, Any]:
        code, ttl = state.devices.start_pairing()
        state.executor.audit.write("pairing_started")
        return {"code": code, "expires_in_s": ttl}

    @app.post("/v1/pair")
    async def pair(request: Request) -> Response:
        if content_type(request) != "application/json":
            return _error(
                state,
                ErrorCode.INVALID_ENVELOPE,
                "Content-Type must be application/json",
            )
        body = await read_body(request, 4096)
        try:
            req = PairRequest.model_validate_json(body or b"")
            device_id, secret, name = state.devices.pair(req.code, req.device_name)
        except (ValidationError, PairingError):
            await asyncio.sleep(state.auth_failure_delay_s)
            state.executor.audit.write("pairing_failed")
            return _error(state, ErrorCode.PAIRING_FAILED, "pairing failed")
        state.executor.audit.write("device_paired", device_id=device_id, name=name)
        return JSONResponse(
            {"device_id": device_id, "device_secret": secret, "agent_name": "JARVIS desktop"},
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/v1/devices")
    async def devices() -> dict[str, Any]:
        return {"devices": state.devices.list_devices()}

    @app.post("/v1/devices/{device_id}/revoke")
    async def revoke(device_id: str) -> Response:
        if not state.devices.revoke(device_id):
            return _error(state, ErrorCode.INVALID_ARGS, "no active device with this id")
        state.hub.close_device(device_id)
        if state.handed_to is not None and state.handed_to.device_id == device_id:
            state.hand_over(None)  # nobody could use JARVIS any more
        control = state.executor.control
        if control.owner == "human" and control.device_id == device_id:
            release_control(state, "this PC")  # a removed phone can no longer do it
        state.executor.audit.write("device_revoked", device_id=device_id)
        return JSONResponse({"revoked": device_id})

    # --- memory ----------------------------------------------------------------
    @app.get("/v1/memories")
    async def memories() -> dict[str, Any]:
        store = state.executor.ctx.memory
        return {"memories": store.all() if store else []}

    @app.post("/v1/memories/{memory_id}/forget")
    async def forget_memory(memory_id: int) -> Response:
        store = state.executor.ctx.memory
        if store is None or not store.forget(memory_id):
            return _error(state, ErrorCode.INVALID_ARGS, "no memory with this number")
        state.executor.audit.write("memory_forgotten", memory_id=memory_id)
        return JSONResponse({"forgotten": memory_id})

    # --- voice -------------------------------------------------------------------
    @app.post("/v1/transcribe")
    async def transcribe(request: Request) -> Response:
        mime = content_type(request)
        if mime not in AUDIO_TYPES:
            return _error(state, ErrorCode.UNSUPPORTED_MEDIA, "unsupported audio type")
        body = await read_body(request, MAX_AUDIO_BYTES)
        if body is None:
            return _error(state, ErrorCode.PAYLOAD_TOO_LARGE, "audio too large (max 4 MB)")
        if not body:
            return _error(state, ErrorCode.INVALID_ARGS, "empty audio")
        if not state.transcribe_bucket.try_take():
            return _error(state, ErrorCode.RATE_LIMITED, "too many transcriptions")
        try:
            state.refuse_others(request.state.principal, "transcribe")
        except ToolError as e:
            return _error(state, e.code, e.message)
        provider = state.provider_factory()
        if provider is None:
            return _error(state, ErrorCode.PLANNER_UNAVAILABLE, "no AI key is set up on the PC")
        try:
            result = await provider.transcribe(
                body, "audio/mp4" if mime == "audio/m4a" else mime, spoken_language(request)
            )
        except ProviderError as e:
            code = ErrorCode.PLANNER_UNAVAILABLE if e.unavailable else ErrorCode.PLANNER_ERROR
            log.warning("transcription failed", extra={"fields": {"error": str(e)}})
            state.executor.audit.write("transcribe_failed", bytes=len(body), error=str(e))
            return _error(state, code, str(e))
        except Exception:
            log.exception("transcription failed")
            return _error(state, ErrorCode.PLANNER_ERROR, "transcription failed")
        state.executor.audit.write(
            "transcribed", bytes=len(body), language=result.language, text_len=len(result.text)
        )
        state.tasks.understood(result.text, result.english)
        return JSONResponse({"text": result.text, "language": result.language})

    # --- WebSocket ---------------------------------------------------------------
    @app.websocket("/v1/ws")
    async def ws_endpoint(ws: WebSocket) -> None:
        bad = state.check_transport(ws.headers)
        authorization, protocol = ws_credential(ws.headers)
        principal = None if bad else state.authenticate(authorization)
        if principal is None:
            if not bad:
                await asyncio.sleep(state.auth_failure_delay_s)
                state.executor.audit.write("auth_failed", path="/v1/ws")
            await ws.close(code=1008)
            return
        await ws.accept(subprotocol=protocol)
        conn = Connection(ws, principal)
        try:
            hello = json.loads(await asyncio.wait_for(ws.receive_text(), HELLO_TIMEOUT_S))
            if not isinstance(hello, dict) or hello.get("type") != "hello":
                raise ValueError
        except (TimeoutError, ValueError, KeyError, WebSocketDisconnect):  # KeyError: no text
            with contextlib.suppress(Exception):
                await ws.close(code=1002)
            return
        # The hello may take seconds: the phone may be removed by now.
        if principal.kind == "device" and not _still_valid(state, principal):
            await ws.close(code=1008)
            return
        # Nothing is awaited here, so no event falls between the greeting and the rest.
        conn.offer(state.event("hello_ok", status_payload(state), record=False))
        _replay(state, conn, hello)
        state.hub.add(conn)
        control = state.executor.control
        if principal.device_id and control.device_id == principal.device_id:
            control.lost = False
        state.executor.audit.write("ws_connected", actor=principal.name)
        writer = asyncio.create_task(_writer(conn))
        beat = asyncio.create_task(_heartbeat(state, conn))
        watching: asyncio.Task[None] | None = None
        try:
            while True:
                try:
                    text = await ws.receive_text()
                except KeyError:
                    conn.offer(_err_event(state, ErrorCode.INVALID_ENVELOPE, "not a text frame"))
                    continue
                if len(text) > MAX_BODY_BYTES:
                    conn.offer(_err_event(state, ErrorCode.PAYLOAD_TOO_LARGE, "frame too large"))
                    continue
                # Re-check the credential on every command (revocation).
                if principal.kind == "device" and not _still_valid(state, principal):
                    break
                try:
                    raw = json.loads(text)
                except (ValueError, RecursionError):
                    conn.offer(_err_event(state, ErrorCode.INVALID_ENVELOPE, "invalid JSON"))
                    continue
                if _is_live(raw):
                    # This answer waits for a change; clicks and keys do not wait with it.
                    if watching is not None:
                        watching.cancel()  # a phone that asks again has given up on that one
                    watching = asyncio.create_task(_watch(state, conn, raw))
                    continue
                _, event = await dispatch(state, principal, raw)
                conn.offer(event)
        except WebSocketDisconnect:
            pass
        finally:
            state.hub.connections.pop(conn, None)
            beat.cancel()
            if watching is not None:
                watching.cancel()
            # Before the wait below, which may be cut off or hang on a phone that is gone.
            state.executor.audit.write("ws_disconnected", actor=principal.name)
            if principal.device_id and not state.hub.device_connected(principal.device_id):
                state.set_voice(principal.device_id, "off")
                state.live.pop(principal.device_id, None)
                if control.device_id == principal.device_id:
                    control.lost = True
                state.tasks.on_device_disconnected(principal.device_id)
            conn.offer(None)
            with contextlib.suppress(Exception):
                await writer

    return app


def _is_live(raw: Any) -> bool:
    if not isinstance(raw, dict) or raw.get("type") != "screen.capture":
        return False
    payload = raw.get("payload")
    return isinstance(payload, dict) and payload.get("after") is not None


async def _watch(state: AgentState, conn: Connection, raw: Any) -> None:
    _, event = await dispatch(state, conn.principal, raw)
    # The phone may have been removed on the PC while it waited.
    if conn in state.hub.connections:
        conn.offer(event)


def _still_valid(state: AgentState, principal: Principal) -> bool:
    return any(
        d["device_id"] == principal.device_id and d["revoked_at"] is None
        for d in state.devices.list_devices()
    )


def _replay(state: AgentState, conn: Connection, hello: dict[str, Any]) -> None:
    last_seq = hello.get("last_seq")
    boot = hello.get("boot_id")
    if last_seq is None or not isinstance(last_seq, int):
        return
    if boot != str(state.boot_id):
        conn.offer(state.event("resync_required", {}, record=False))
        return
    buffered = [e for e in state.events if e["seq"] > last_seq]
    oldest = state.events[0]["seq"] if state.events else state.seq + 1
    if oldest > last_seq + 1 and state.seq > last_seq:
        conn.offer(state.event("resync_required", {}, record=False))
        return
    for e in buffered:
        # The greeting has every open question complete; the buffer keeps no texts of them.
        if e["type"] != "approval_requested":
            conn.offer(e)


async def _writer(conn: Connection) -> None:
    while True:
        event = await conn.queue.get()
        if event is None or event.get("__close__"):
            with contextlib.suppress(Exception):
                await conn.ws.close(code=1008 if event else 1000)
            return
        try:
            await conn.ws.send_json(event)
        except Exception:
            return


async def _heartbeat(state: AgentState, conn: Connection) -> None:
    while True:
        await asyncio.sleep(HEARTBEAT_S)
        conn.offer(state.event("heartbeat", {}, record=False))
