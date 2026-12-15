"""Generate the language-neutral JSON Schemas published in packages/protocol/."""

from __future__ import annotations

import json
from typing import Any

from jarvis_desktop.protocol.envelopes import (
    CommandEnvelope,
    ErrorCode,
    ErrorPayload,
    EventEnvelope,
    ToolInvokePayload,
)
from jarvis_desktop.tools.registry import TOOLS

SCHEMA_DRAFT = "https://json-schema.org/draft/2020-12/schema"


def _with_meta(schema: dict[str, Any], schema_id: str) -> dict[str, Any]:
    return {"$schema": SCHEMA_DRAFT, "$id": schema_id, **schema}


def build_schemas() -> dict[str, dict[str, Any]]:
    base = "https://jarvis.local/protocol/v1/"
    out = {
        "command.envelope.schema.json": CommandEnvelope.model_json_schema(),
        "event.envelope.schema.json": EventEnvelope.model_json_schema(mode="serialization"),
        "tool.invoke.payload.schema.json": ToolInvokePayload.model_json_schema(),
        "error.payload.schema.json": ErrorPayload.model_json_schema(),
        "errors.schema.json": {
            "title": "ErrorCode",
            "type": "string",
            "enum": [c.value for c in ErrorCode],
        },
        "tools.schema.json": {
            "title": "ToolArguments",
            "description": "Argument schema for each Phase 1 tool, keyed by tool name.",
            "type": "object",
            "properties": {
                name: spec.args_model.model_json_schema() for name, spec in sorted(TOOLS.items())
            },
        },
    }
    return {name: _with_meta(s, base + name) for name, s in out.items()}


def render(schema: dict[str, Any]) -> str:
    return json.dumps(schema, indent=2, ensure_ascii=False, sort_keys=False) + "\n"
