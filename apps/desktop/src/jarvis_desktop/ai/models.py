"""Structured outputs expected from the model. Everything it returns is
re-validated here and again by the tool registry + policy before execution."""

from __future__ import annotations

import json
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, field_validator


def _clip(limit: int) -> BeforeValidator:
    """Shorten over-long display text instead of rejecting the whole answer."""
    return BeforeValidator(lambda v: v[:limit] if isinstance(v, str) else v)


class ProposedAction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool: Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")]
    # JSON-encoded object. A string keeps the response schema simple and lets
    # the agent validate the arguments itself against the tool's model.
    args_json: Annotated[str, Field(max_length=4000)] = "{}"
    description: Annotated[str, _clip(200), Field(min_length=1, max_length=200)]

    @field_validator("args_json")
    @classmethod
    def _is_object(cls, v: str) -> str:
        try:
            parsed = json.loads(v or "{}")
        except ValueError:
            raise ValueError("args_json must be a JSON object") from None
        if not isinstance(parsed, dict):
            raise ValueError("args_json must be a JSON object")
        return v or "{}"

    @property
    def args(self) -> dict[str, Any]:
        result: dict[str, Any] = json.loads(self.args_json)
        return result


class AgentDecision(BaseModel):
    """One step of the observe -> decide -> act loop."""

    model_config = ConfigDict(extra="ignore")

    status: Literal["continue", "done", "need_user_input", "cannot_do"]
    summary: Annotated[str, _clip(600), Field(max_length=600)] = ""
    action: ProposedAction | None = None
    question: Annotated[str, _clip(500), Field(max_length=500)] | None = None
    # With "done": text copied from the screen that proves it. Checked by the agent.
    evidence: Annotated[str, _clip(300), Field(max_length=300)] = ""


# JSON Schema handed to the model (kept to widely supported keywords).
DECISION_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "status": {
            "type": "string",
            "enum": ["continue", "done", "need_user_input", "cannot_do"],
        },
        "summary": {"type": "string", "description": "Short user-facing progress note."},
        "action": {
            "type": "object",
            "properties": {
                "tool": {"type": "string"},
                "args_json": {"type": "string", "description": "JSON object of tool arguments"},
                "description": {"type": "string"},
            },
            "required": ["tool", "args_json", "description"],
        },
        "question": {"type": "string"},
        "evidence": {
            "type": "string",
            "description": "Only with status done: exact text copied from OBSERVATION as proof",
        },
    },
    "required": ["status", "summary"],
}


class Transcript(BaseModel):
    model_config = ConfigDict(extra="ignore")

    has_speech: bool = True
    text: Annotated[str, Field(max_length=4000)]
    language: Literal["en", "bn", "banglish", "mixed"] = "mixed"


TRANSCRIPT_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    # has_speech first: the model decides whether anyone spoke before writing text.
    "properties": {
        "has_speech": {
            "type": "boolean",
            "description": "True only if a person clearly speaks in the audio",
        },
        "text": {"type": "string"},
        "language": {"type": "string", "enum": ["en", "bn", "banglish", "mixed"]},
    },
    "required": ["has_speech", "text", "language"],
    "propertyOrdering": ["has_speech", "text", "language"],
}
