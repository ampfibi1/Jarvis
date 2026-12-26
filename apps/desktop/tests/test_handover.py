"""Handover: one phone, chosen on the PC, alone uses JARVIS."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from test_controller import agent  # noqa: F401 - a real agent in a thread
from test_remote import PUBLIC, local, pair_device, provider, rstate  # noqa: F401

from conftest import envelope
from jarvis_desktop.config import Settings
from jarvis_desktop.note import note_for
from jarvis_desktop.voice.talk import Talk, View


def _phone(local: TestClient, name: str) -> tuple[TestClient, str]:  # noqa: F811
    device_id, secret = pair_device(local, name)
    headers = {"Authorization": f"Bearer {device_id}.{secret}"}
    return TestClient(local.app, base_url=f"https://{PUBLIC}", headers=headers), device_id


def _send(c: TestClient, type_: str, payload: dict[str, Any] | None = None) -> Any:
    return c.post("/v1/commands", json=envelope(type_, payload)).json()


def _code(event: Any) -> str | None:
    return event["payload"].get("code") if event["type"] == "error" else None


@pytest.fixture
def two(local, rstate):  # noqa: F811
    chosen, chosen_id = _phone(local, "Pixel 9")
    other, other_id = _phone(local, "iPad")
    return chosen, chosen_id, other, other_id


MOVE = {"tool": "mouse_move", "args": {"x": 5, "y": 5}}
TASK = {"instruction": "What is 2 + 2?", "source": "text", "language": None}


def test_only_the_chosen_phone_uses_jarvis(two, local, rstate) -> None:  # noqa: F811
    chosen, chosen_id, other, _ = two
    assert rstate.hand_over(chosen_id)
    for c in (other, local):
        for type_, payload in [
            ("control.take", {}),
            ("manual.input", MOVE),
            ("task.submit", TASK),
            ("routine.run", {"routine_id": 1}),
        ]:
            assert _code(_send(c, type_, payload)) == "HANDED_OVER", type_
        r = c.post("/v1/transcribe", content=b"x", headers={"Content-Type": "audio/wav"})
        assert r.status_code == 409 and r.json()["payload"]["code"] == "HANDED_OVER"
    assert _code(_send(other, "screen.capture", {"monitor": 1})) == "HANDED_OVER"
    assert _code(_send(other, "resume")) == "HANDED_OVER"
    assert _code(_send(chosen, "control.take")) is None
    assert _code(_send(chosen, "manual.input", MOVE)) is None
    assert _code(_send(chosen, "screen.capture", {"monitor": 1})) is None

    status = _send(other, "status.get")["payload"]  # it still sees how the PC is
    assert status["handed_to"] == {"device_id": chosen_id, "name": "Pixel 9"}


def test_everyone_can_stop_it_and_the_pc_can_go_on(two, local, rstate) -> None:  # noqa: F811
    _, chosen_id, other, _ = two
    rstate.hand_over(chosen_id)
    assert _send(other, "emergency_stop")["type"] == "stopped"
    assert rstate.executor.kill.tripped
    assert _send(local, "resume")["type"] == "resumed"


def test_taking_it_back_ends_it(two, rstate) -> None:  # noqa: F811
    _, chosen_id, other, _ = two
    rstate.hand_over(chosen_id)
    rstate.hand_over(None)
    assert _code(_send(other, "control.take")) is None
    assert _send(other, "status.get")["payload"]["handed_to"] is None


def test_a_handover_takes_the_mouse_from_another_phone(two, rstate) -> None:  # noqa: F811
    _, chosen_id, other, _ = two
    _send(other, "control.take")
    rstate.hand_over(chosen_id)
    deadline = time.monotonic() + 5
    while rstate.executor.control.owner == "human" and time.monotonic() < deadline:
        time.sleep(0.01)
    assert rstate.executor.control.owner == "ai"


def test_removing_the_chosen_phone_ends_the_handover(two, local, rstate) -> None:  # noqa: F811
    _, chosen_id, other, other_id = two
    rstate.hand_over(chosen_id)
    assert local.post(f"/v1/devices/{chosen_id}/revoke").status_code == 200
    assert rstate.handed_to is None
    assert _code(_send(other, "control.take")) is None
    assert not rstate.hand_over(chosen_id)  # it is no longer there
    assert not rstate.hand_over("0" * 16)
    assert rstate.handed_to is None
    assert rstate.hand_over(other_id)


def test_the_pc_does_not_listen_meanwhile() -> None:
    class Agent:
        def status(self) -> dict[str, Any]:
            phone = {"device_id": "a", "name": "Pixel 9"}
            return {"state": "ready", "can_listen": True, "handed_to": phone}

        def __getattr__(self, name: str) -> Any:
            return lambda *_a: None

    def microphone() -> Any:
        raise AssertionError("the microphone was opened")

    talk = Talk(Agent(), microphone, lambda *_: None, lambda: False)
    talk.start()
    deadline = time.monotonic() + 5
    while talk.running and time.monotonic() < deadline:
        time.sleep(0.01)
    assert talk.view.help == "take_back" and "Pixel 9" in str(talk.view.problem)
    note = note_for(talk.view, None)
    assert note is not None and [b[1] for b in note.buttons] == ["take_back"]
    assert not talk.on and talk.view != View()


def _saved(c: Any) -> str:
    path: Path = c.settings.data_dir / "settings.env"
    return path.read_text(encoding="utf-8")


def test_both_settings_are_kept(agent) -> None:  # noqa: F811
    c, runtime = agent
    code, _ = runtime.state.devices.start_pairing()
    device_id, _, _ = runtime.state.devices.pair(code, "Pixel 9")
    assert c.hand_over(device_id) and c.handed_to == {"device_id": device_id, "name": "Pixel 9"}
    assert f"JARVIS_HANDED_TO={device_id}" in _saved(c)
    assert Settings.from_env().handed_to == device_id
    assert c.hand_over(None) and c.handed_to is None
    assert Settings.from_env().handed_to == ""

    assert not runtime.executor.full_access
    c.set_full_access(True)
    assert runtime.executor.full_access and (c.live_status() or {})["full_access"] is True
    assert Settings.from_env().full_access is True
    c.set_full_access(False)
    assert not runtime.executor.full_access and Settings.from_env().full_access is False
