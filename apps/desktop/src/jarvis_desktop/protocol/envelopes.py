"""Wire contract shared with future clients (CLI now, phone in Phase 3).

The JSON Schemas in ``packages/protocol/`` are generated from these models
(``scripts/gen_protocol_schemas.py``) and a test fails if they drift.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

PROTOCOL_VERSION = 1


class ErrorCode(StrEnum):
    UNAUTHORIZED = "UNAUTHORIZED"
    FORBIDDEN = "FORBIDDEN"
    INVALID_ENVELOPE = "INVALID_ENVELOPE"
    UNSUPPORTED_PROTOCOL = "UNSUPPORTED_PROTOCOL"
    PAYLOAD_TOO_LARGE = "PAYLOAD_TOO_LARGE"
    EXPIRED = "EXPIRED"
    CLOCK_SKEW = "CLOCK_SKEW"
    DUPLICATE_REQUEST = "DUPLICATE_REQUEST"
    UNKNOWN_COMMAND = "UNKNOWN_COMMAND"
    UNKNOWN_TOOL = "UNKNOWN_TOOL"
    INVALID_ARGS = "INVALID_ARGS"
    POLICY_DENIED = "POLICY_DENIED"
    APPROVAL_REQUIRED = "APPROVAL_REQUIRED"
    APP_NOT_ALLOWED = "APP_NOT_ALLOWED"
    APP_NOT_FOUND = "APP_NOT_FOUND"
    OUT_OF_BOUNDS = "OUT_OF_BOUNDS"
    FOCUS_MISMATCH = "FOCUS_MISMATCH"
    FOCUS_FAILED = "FOCUS_FAILED"
    TARGET_ELEVATED = "TARGET_ELEVATED"
    AGENT_STOPPED = "AGENT_STOPPED"
    BUSY = "BUSY"
    RATE_LIMITED = "RATE_LIMITED"
    TOOL_TIMEOUT = "TOOL_TIMEOUT"
    TOOL_FAILED = "TOOL_FAILED"
    INTERNAL = "INTERNAL"


HTTP_STATUS: dict[ErrorCode, int] = {
    ErrorCode.UNAUTHORIZED: 401,
    ErrorCode.FORBIDDEN: 403,
    ErrorCode.INVALID_ENVELOPE: 400,
    ErrorCode.UNSUPPORTED_PROTOCOL: 400,
    ErrorCode.PAYLOAD_TOO_LARGE: 413,
    ErrorCode.EXPIRED: 400,
    ErrorCode.CLOCK_SKEW: 400,
    ErrorCode.DUPLICATE_REQUEST: 409,
    ErrorCode.UNKNOWN_COMMAND: 400,
    ErrorCode.UNKNOWN_TOOL: 400,
    ErrorCode.INVALID_ARGS: 422,
    ErrorCode.POLICY_DENIED: 403,
    ErrorCode.APPROVAL_REQUIRED: 403,
    ErrorCode.APP_NOT_ALLOWED: 403,
    ErrorCode.APP_NOT_FOUND: 404,
    ErrorCode.OUT_OF_BOUNDS: 422,
    ErrorCode.FOCUS_MISMATCH: 409,
    ErrorCode.FOCUS_FAILED: 409,
    ErrorCode.TARGET_ELEVATED: 403,
    ErrorCode.AGENT_STOPPED: 423,
    ErrorCode.BUSY: 409,
    ErrorCode.RATE_LIMITED: 429,
    ErrorCode.TOOL_TIMEOUT: 504,
    ErrorCode.TOOL_FAILED: 500,
    ErrorCode.INTERNAL: 500,
}


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ToolInvokePayload(_Strict):
    tool: Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")]
    args: dict[str, Any] = Field(default_factory=dict)


class EmptyPayload(_Strict):
    pass


CommandType = Literal["tool.invoke", "status.get", "emergency_stop", "resume"]


class CommandEnvelope(_Strict):
    """A command from a client. ``payload`` shape depends on ``type``."""

    protocol: Literal[1]
    request_id: UUID
    issued_at: AwareDatetime
    expires_at: AwareDatetime
    type: CommandType
    task_id: UUID | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


EventType = Literal["tool_result", "error", "status", "stopped", "resumed"]


class ErrorPayload(_Strict):
    code: ErrorCode
    message: str


class EventEnvelope(_Strict):
    protocol: Literal[1] = 1
    event_id: UUID
    seq: int
    boot_id: UUID
    ts: datetime
    type: EventType
    request_id: UUID | None = None
    task_id: UUID | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
