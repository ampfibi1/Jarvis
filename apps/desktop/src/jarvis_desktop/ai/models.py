"""Structured outputs expected from the model. Everything it returns is
re-validated here and again by the tool registry + policy before execution."""

from __future__ import annotations

import json
import re
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, field_validator

from jarvis_desktop.protocol.envelopes import LANGUAGE_PATTERN
from jarvis_desktop.text import whole


def _clip(limit: int) -> BeforeValidator:
    """Shorten over-long display text instead of rejecting the whole answer."""
    return BeforeValidator(lambda v: whole(v)[:limit] if isinstance(v, str) else v)


def _language(value: object) -> str:
    """A tidy BCP-47 tag; "mixed" for anything the model made up."""
    parts = str(value or "").strip().replace("_", "-").split("-")
    tag = "-".join([parts[0].lower(), *parts[1:]])
    return tag if re.fullmatch(LANGUAGE_PATTERN, tag) else "mixed"


class ProposedAction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool: Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")]
    # JSON-encoded object. A string keeps the response schema simple and lets
    # the agent validate the arguments itself against the tool's model.
    args_json: Annotated[str, Field(max_length=4000)] = "{}"
    description: Annotated[str, _clip(200), Field(min_length=1, max_length=200)]
    # The same sentence in the user's language, for the phone to show and say.
    say: Annotated[str, _clip(200), Field(max_length=200)] = ""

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

    # "answer": the task was only a question or talk, and `summary` is the whole reply.
    status: Literal["answer", "continue", "done", "need_user_input", "cannot_do"]
    summary: Annotated[str, _clip(1200), Field(max_length=1200)] = ""
    action: ProposedAction | None = None
    question: Annotated[str, _clip(500), Field(max_length=500)] | None = None
    # With "done": text copied from the screen that proves it. Checked by the agent.
    evidence: Annotated[str, _clip(300), Field(max_length=300)] = ""
    # What the model wants to know again at its next step (it has no other memory).
    notes: Annotated[str, _clip(800), Field(max_length=800)] = ""
    # The name, if TASK asks to keep the last request as a routine. Small models fill this
    # in reliably, but often say "saved" without calling the tool.
    save_as: Annotated[str, _clip(60), Field(max_length=60)] = ""
    # Nothing is left to do once `action` has worked: no other look at the screen is needed.
    last: bool = False


# JSON Schema handed to the model (kept to widely supported keywords).
DECISION_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "status": {
            "type": "string",
            "enum": ["answer", "continue", "done", "need_user_input", "cannot_do"],
        },
        "summary": {"type": "string", "description": "Short user-facing progress note."},
        "action": {
            "type": "object",
            "properties": {
                "tool": {"type": "string"},
                "args_json": {"type": "string", "description": "JSON object of tool arguments"},
                "description": {"type": "string", "description": "What this does, in English"},
                "say": {"type": "string", "description": "description in the language of TASK"},
            },
            "required": ["tool", "args_json", "description"],
        },
        "question": {"type": "string"},
        "evidence": {
            "type": "string",
            "description": "Only with status done: exact text copied from OBSERVATION as proof",
        },
        "notes": {
            "type": "string",
            "description": "Facts found so far that later steps need; replaces your old notes",
        },
        "save_as": {
            "type": "string",
            "description": "Only if TASK, in any language, asks to save, keep or name what was "
            "just done (LAST FINISHED REQUEST): the name from TASK. Never for files. Else empty",
        },
        "last": {
            "type": "boolean",
            "description": "True only if this action finishes all of TASK and nothing is left",
        },
    },
    "required": ["status", "summary"],
}


def strict(schema: dict[str, Any]) -> dict[str, Any]:
    """The same schema for services that insist on every field: optional ones may be null."""
    if schema.get("type") == "array":
        return {**schema, "items": strict(schema["items"])}
    if schema.get("type") != "object":
        return schema
    needed = schema.get("required", [])
    fields = {name: strict(field) for name, field in schema["properties"].items()}
    return {
        "type": "object",
        "properties": {
            name: field if name in needed else {"anyOf": [field, {"type": "null"}]}
            for name, field in fields.items()
        },
        "required": list(fields),
        "additionalProperties": False,
    }


class Transcript(BaseModel):
    model_config = ConfigDict(extra="ignore")

    has_speech: bool = True
    text: Annotated[
        str,
        BeforeValidator(lambda v: whole(v) if isinstance(v, str) else v),
        Field(max_length=4000),
    ]
    language: Annotated[str, BeforeValidator(_language)] = "mixed"
    english: Annotated[
        str,
        BeforeValidator(lambda v: whole(v)[:4000] if isinstance(v, str) else ""),
    ] = ""  # the same command in English, so that it can run without another question


TRANSCRIPT_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    # has_speech first: the model decides whether anyone spoke before writing text.
    "properties": {
        "has_speech": {
            "type": "boolean",
            "description": "True only if a person clearly speaks in the audio",
        },
        "text": {"type": "string"},
        "language": {
            "type": "string",
            "description": "BCP-47 tag of the main language, e.g. en, bn, es, pt-BR, hi, zh-Hans",
        },
        "english": {
            "type": "string",
            "description": "text as a short English command; empty if text is English",
        },
    },
    "required": ["has_speech", "text", "language"],
    "propertyOrdering": ["has_speech", "text", "language", "english"],
}
