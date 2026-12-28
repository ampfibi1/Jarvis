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
    CONTROL_HELD_BY_HUMAN = "CONTROL_HELD_BY_HUMAN"
    NOT_IN_CONTROL = "NOT_IN_CONTROL"
    TASK_NOT_FOUND = "TASK_NOT_FOUND"
    APPROVAL_NOT_FOUND = "APPROVAL_NOT_FOUND"
    APPROVAL_MISMATCH = "APPROVAL_MISMATCH"
    PAIRING_FAILED = "PAIRING_FAILED"
    PLANNER_UNAVAILABLE = "PLANNER_UNAVAILABLE"
    PLANNER_ERROR = "PLANNER_ERROR"
    UNSUPPORTED_MEDIA = "UNSUPPORTED_MEDIA"
    HANDED_OVER = "HANDED_OVER"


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
    ErrorCode.CONTROL_HELD_BY_HUMAN: 409,
    ErrorCode.NOT_IN_CONTROL: 409,
    ErrorCode.TASK_NOT_FOUND: 404,
    ErrorCode.APPROVAL_NOT_FOUND: 404,
    ErrorCode.APPROVAL_MISMATCH: 409,
    ErrorCode.PAIRING_FAILED: 401,
    ErrorCode.PLANNER_UNAVAILABLE: 503,
    ErrorCode.PLANNER_ERROR: 502,
    ErrorCode.UNSUPPORTED_MEDIA: 415,
    ErrorCode.HANDED_OVER: 409,
}


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ToolInvokePayload(_Strict):
    tool: Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")]
    args: dict[str, Any] = Field(default_factory=dict)


class EmptyPayload(_Strict):
    pass


CommandType = Literal[
    "tool.invoke",
    "status.get",
    "emergency_stop",
    "resume",
    "task.submit",
    "task.cancel",
    "task.pause",
    "task.resume",
    "task.answer",
    "task.say",
    "approval.respond",
    "control.take",
    "control.release",
    "manual.input",
    "screen.capture",
    "routine.save",
    "routine.run",
    "routine.delete",
    "voice.state",
    "ai.setup",
]


class CommandEnvelope(_Strict):
    """A command from a client. ``payload`` shape depends on ``type``."""

    protocol: Literal[1]
    request_id: UUID
    issued_at: AwareDatetime
    expires_at: AwareDatetime
    type: CommandType
    task_id: UUID | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


EventType = Literal[
    "tool_result",
    "error",
    "status",
    "stopped",
    "resumed",
    "hello_ok",
    "heartbeat",
    "resync_required",
    "task_created",
    "task_updated",
    "step_updated",
    "approval_requested",
    "approval_resolved",
    "control_changed",
    "screenshot",
    "routines_changed",
]


# Any language: a BCP-47 tag such as "es", "pt-BR" or "hi-Latn" (Hindi in Latin
# letters). "banglish" and "mixed" come from phones older than 0.8.
LANGUAGE_PATTERN = r"^([a-z]{2,3}(-[A-Za-z0-9]{2,8}){0,3}|banglish|mixed)$"
LanguageTag = Annotated[str, Field(pattern=LANGUAGE_PATTERN, max_length=35)]


class TaskSubmitPayload(_Strict):
    instruction: Annotated[str, Field(min_length=1, max_length=2000)]
    source: Literal["text", "voice"] = "text"
    language: LanguageTag | None = None


class TaskRefPayload(_Strict):
    task_id: UUID


class TaskAnswerPayload(_Strict):
    task_id: UUID
    answer: Annotated[str, Field(min_length=1, max_length=500)]
    # As with task.submit: text from this PC may come from another AI program.
    source: Literal["voice", "text"] = "text"


class TaskSayPayload(_Strict):
    """What the user said while the task was running."""

    task_id: UUID
    text: Annotated[str, Field(min_length=1, max_length=2000)]


class ApprovalRespondPayload(_Strict):
    approval_id: UUID
    # approve_task: also everything harmless in the offered app or website, until the
    # task ends.
    decision: Literal["approve", "approve_task", "reject"]
    step_hash: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


MANUAL_TOOLS = (
    "mouse_move",
    "mouse_click",
    "mouse_scroll",
    "keyboard_type",
    "keyboard_press",
    "keyboard_hotkey",
)


class ManualInputPayload(_Strict):
    tool: Literal[
        "mouse_move",
        "mouse_click",
        "mouse_scroll",
        "keyboard_type",
        "keyboard_press",
        "keyboard_hotkey",
    ]
    args: dict[str, Any] = Field(default_factory=dict)


class ScreenCapturePayload(_Strict):
    monitor: Annotated[int, Field(ge=0, le=16)] = 0
    max_width: Annotated[int, Field(ge=320, le=1600)] = 1280
    # The number of the picture that the phone has (0: none). The answer comes when there is
    # another one, and may hold only the part that changed.
    after: Annotated[int, Field(ge=0)] | None = None


class RoutineSavePayload(_Strict):
    task_id: UUID
    name: Annotated[str, Field(min_length=2, max_length=60)]


class VoiceStatePayload(_Strict):
    """What the phone's microphone is doing, for the water ball."""

    state: Literal["listening", "thinking", "off"]


class RoutineRefPayload(_Strict):
    routine_id: Annotated[int, Field(ge=1)]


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
