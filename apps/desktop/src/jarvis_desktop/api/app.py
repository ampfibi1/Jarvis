"""Local HTTP API (Phase 1).

Request pipeline for ``POST /v1/commands``:
host/origin check -> bearer auth -> size limit -> envelope schema ->
freshness/replay -> dispatch (executor applies validation + policy).
"""

from __future__ import annotations

import asyncio
import collections
import json
import logging
import sys
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from pydantic import ValidationError

from jarvis_desktop import __version__
from jarvis_desktop.orchestration.executor import Executor
from jarvis_desktop.protocol.envelopes import (
    HTTP_STATUS,
    PROTOCOL_VERSION,
    CommandEnvelope,
    ErrorCode,
    EventEnvelope,
    EventType,
    ToolInvokePayload,
)
from jarvis_desktop.security.auth import token_matches
from jarvis_desktop.security.ratelimit import TokenBucket
from jarvis_desktop.security.replay import FreshnessError, ReplayGuard
from jarvis_desktop.tools.registry import TOOLS, ToolError

log = logging.getLogger(__name__)

MAX_BODY_BYTES = 64 * 1024


@dataclass
class AgentState:
    token: str
    port: int
    executor: Executor
    boot_time: datetime = field(default_factory=lambda: datetime.now(UTC))
    boot_id: uuid.UUID = field(default_factory=uuid.uuid4)
    seq: int = 0
    events: collections.deque[dict[str, Any]] = field(
        default_factory=lambda: collections.deque(maxlen=256)
    )
    replay: ReplayGuard = field(init=False)
    auth_failures: TokenBucket = field(default_factory=lambda: TokenBucket(0.2, 10))
    clock: Callable[[], datetime] = field(default=lambda: datetime.now(UTC))
    auth_failure_delay_s: float = 0.25

    def __post_init__(self) -> None:
        self.replay = ReplayGuard(self.boot_time)

    def allowed_hosts(self) -> set[str]:
        hosts = {"127.0.0.1", "localhost", "[::1]"}
        return {f"{h}:{self.port}" for h in hosts}

    def event(
        self,
        type_: EventType,
        payload: dict[str, Any],
        request_id: uuid.UUID | None = None,
        task_id: uuid.UUID | None = None,
        record: bool = True,
    ) -> dict[str, Any]:
        self.seq += 1
        env = EventEnvelope(
            event_id=uuid.uuid4(),
            seq=self.seq,
            boot_id=self.boot_id,
            ts=self.clock(),
            type=type_,
            request_id=request_id,
            task_id=task_id,
            payload=payload,
        ).model_dump(mode="json")
        # Ring buffer for Phase 3 resume; screenshots are not retained.
        if record:
            self.events.append({**env, "payload": _strip_images(env["payload"])})
        return env


def _strip_images(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _strip_images(v) for k, v in value.items() if k != "image_base64"}
    return value


def _error(
    state: AgentState,
    code: ErrorCode,
    message: str,
    request_id: uuid.UUID | None = None,
    task_id: uuid.UUID | None = None,
    *,
    record: bool = True,
    status: int | None = None,
) -> JSONResponse:
    body = state.event(
        "error", {"code": code.value, "message": message}, request_id, task_id, record=record
    )
    return JSONResponse(body, status_code=status or HTTP_STATUS[code])


def create_app(state: AgentState, dev_mode: bool = False) -> FastAPI:
    app = FastAPI(
        title="JARVIS desktop agent",
        version=__version__,
        docs_url="/docs" if dev_mode else None,
        redoc_url=None,
        openapi_url="/openapi.json" if dev_mode else None,
    )
    app.state.agent = state

    @app.middleware("http")
    async def guard(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        # DNS-rebinding defence: only literal loopback Host values on our port.
        host = request.headers.get("host", "")
        if host not in state.allowed_hosts():
            # 421 Misdirected Request; pre-auth errors are not kept in the
            # event buffer so unauthenticated callers cannot flush history.
            return _error(
                state, ErrorCode.FORBIDDEN, "invalid Host header", record=False, status=421
            )
        # Browser/CSRF defence: browsers send Origin on cross-site requests;
        # legitimate clients (CLI, future phone app) do not.
        if "origin" in request.headers:
            return _error(
                state, ErrorCode.FORBIDDEN, "browser-originated requests are refused", record=False
            )
        if request.url.path in ("/v1/healthz",):
            return await call_next(request)
        if dev_mode and request.url.path in ("/docs", "/openapi.json"):
            return await call_next(request)
        if not token_matches(state.token, request.headers.get("authorization")):
            await asyncio.sleep(state.auth_failure_delay_s)  # slows guessing
            state.executor.audit.write("auth_failed", path=request.url.path[:64])
            if not state.auth_failures.try_take():
                return _error(
                    state, ErrorCode.RATE_LIMITED, "too many failed authentications", record=False
                )
            return _error(
                state, ErrorCode.UNAUTHORIZED, "missing or invalid bearer token", record=False
            )
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/v1/healthz")
    async def healthz() -> dict[str, Any]:
        return {"ok": True}

    @app.get("/v1/status")
    async def status() -> dict[str, Any]:
        return state.event("status", _status_payload(state))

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
    async def stop() -> dict[str, Any]:
        return _do_stop(state, "api", None)

    @app.post("/v1/commands")
    async def commands(request: Request) -> Response:
        ctype = request.headers.get("content-type", "").split(";")[0].strip().lower()
        if ctype != "application/json":
            return _error(
                state, ErrorCode.INVALID_ENVELOPE, "Content-Type must be application/json"
            )
        declared = request.headers.get("content-length")
        if declared is not None and (not declared.isdigit() or int(declared) > MAX_BODY_BYTES):
            return _error(state, ErrorCode.PAYLOAD_TOO_LARGE, "body too large")
        chunks: list[bytes] = []
        size = 0
        async for chunk in request.stream():
            size += len(chunk)
            if size > MAX_BODY_BYTES:
                return _error(state, ErrorCode.PAYLOAD_TOO_LARGE, "body too large")
            chunks.append(chunk)
        try:
            raw = json.loads(b"".join(chunks))
        except (ValueError, UnicodeDecodeError):
            return _error(state, ErrorCode.INVALID_ENVELOPE, "body is not valid JSON")
        if isinstance(raw, dict) and raw.get("protocol") not in (None, PROTOCOL_VERSION):
            return _error(state, ErrorCode.UNSUPPORTED_PROTOCOL, "unsupported protocol version")
        try:
            cmd = CommandEnvelope.model_validate(raw)
        except ValidationError as e:
            fields = ", ".join(
                ".".join(str(p) for p in err["loc"]) or "(root)"
                for err in e.errors(include_url=False, include_input=False)
            )
            return _error(state, ErrorCode.INVALID_ENVELOPE, f"invalid fields: {fields}"[:300])

        rid, tid = cmd.request_id, cmd.task_id
        # Emergency stop is honoured before freshness checks: a late or
        # duplicated stop is still a stop. It can never *start* an action.
        if cmd.type == "emergency_stop":
            return JSONResponse(_do_stop(state, "command", rid, tid))
        try:
            state.replay.check(str(rid), cmd.issued_at, cmd.expires_at, state.clock())
        except FreshnessError as e:
            return _error(state, ErrorCode(e.code), e.message, rid, tid)

        if cmd.type == "status.get":
            return JSONResponse(state.event("status", _status_payload(state), rid, tid))
        if cmd.type == "resume":
            # Only via a fresh, non-replayed envelope (never the bare /v1/stop style).
            try:
                state.executor.resume()
            except ToolError as e:
                return _error(state, e.code, e.message, rid, tid)
            return JSONResponse(state.event("resumed", _status_payload(state), rid, tid))
        # tool.invoke
        try:
            payload = ToolInvokePayload.model_validate(cmd.payload)
        except ValidationError:
            return _error(
                state, ErrorCode.INVALID_ENVELOPE, "invalid tool.invoke payload", rid, tid
            )
        try:
            result = await state.executor.invoke(payload.tool, payload.args, str(rid))
        except ToolError as e:
            return _error(state, e.code, e.message, rid, tid)
        return JSONResponse(
            state.event("tool_result", {"tool": payload.tool, "result": result}, rid, tid)
        )

    return app


def _do_stop(
    state: AgentState, source: str, rid: uuid.UUID | None, tid: uuid.UUID | None = None
) -> dict[str, Any]:
    state.executor.trip(f"stop:{source}")
    return state.event("stopped", _status_payload(state), rid, tid)


def _status_payload(state: AgentState) -> dict[str, Any]:
    kill = state.executor.kill
    return {
        "version": __version__,
        "platform": sys.platform,
        "adapter": state.executor.ctx.adapter.name,
        "state": "stopped" if kill.tripped else "ready",
        "stop_reason": kill.reason,
        "busy": state.executor.busy,
        "uptime_s": round(time.time() - state.boot_time.timestamp()),
        "tools": sorted(TOOLS),
        "apps": state.executor.ctx.apps.ids(),
    }
