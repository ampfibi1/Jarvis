"""Unit/contract: published JSON Schemas match the Python models and validate
real messages produced by the agent."""

from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest
from fastapi.testclient import TestClient

from conftest import envelope
from jarvis_desktop.protocol.schemas import build_schemas, render

PROTOCOL_DIR = Path(__file__).resolve().parents[3] / "packages" / "protocol"


@pytest.mark.parametrize("name", sorted(build_schemas()))
def test_published_schema_is_up_to_date(name: str) -> None:
    path = PROTOCOL_DIR / name
    assert path.exists(), f"run scripts/gen_protocol_schemas.py ({name} missing)"
    assert path.read_text(encoding="utf-8") == render(build_schemas()[name]), (
        f"{name} is stale: run scripts/gen_protocol_schemas.py"
    )


def _schema(name: str) -> dict:
    return json.loads((PROTOCOL_DIR / name).read_text(encoding="utf-8"))


def test_command_schema_validates_client_envelopes() -> None:
    schema = _schema("command.envelope.schema.json")
    jsonschema.validate(envelope("status.get"), schema)
    bad = envelope("status.get")
    bad["unexpected"] = True
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(bad, schema)


def test_event_schema_validates_agent_events(client: TestClient, invoke) -> None:
    schema = _schema("event.envelope.schema.json")
    jsonschema.validate(client.get("/v1/status").json(), schema)
    jsonschema.validate(invoke("run_shell").json(), schema)
    jsonschema.validate(invoke("capture_screenshot").json(), schema)
    err = invoke("run_shell").json()["payload"]
    jsonschema.validate(err, _schema("error.payload.schema.json"))


def test_the_phone_app_counts_up_with_every_version() -> None:
    """Android tells an update from what is installed by this number, not by the name."""
    from jarvis_desktop import __version__

    app = json.loads(
        (PROTOCOL_DIR.parents[1] / "apps/mobile/app.json").read_text(encoding="utf-8")
    )["expo"]
    major, minor, patch = (int(n) for n in __version__.split("."))
    assert app["version"] == __version__
    assert app["android"]["versionCode"] == major * 100_000 + minor * 100 + patch
