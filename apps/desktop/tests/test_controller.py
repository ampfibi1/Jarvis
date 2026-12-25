"""The logic behind the JARVIS window, against a real agent running in a thread."""

from __future__ import annotations

import json
import socket
import threading
import time
import urllib.request
from collections.abc import Iterator
from typing import Any
from urllib.parse import parse_qsl

import pytest

from jarvis_desktop.config import Settings
from jarvis_desktop.controller import (
    Controller,
    _TalkAgent,
    pairing_link,
    qr_matrix,
)
from jarvis_desktop.link.identity import Identity, b64
from jarvis_desktop.link.service import LinkService
from jarvis_desktop.voice.talk import TalkError


def _link(relay: str = "") -> LinkService:
    return LinkService(Identity(b"\x01" * 32, "s" * 43), "127.0.0.1:1", relay=relay, direct_port=2)


def test_pairing_link(monkeypatch) -> None:
    monkeypatch.setattr("jarvis_desktop.link.service.own_addresses", lambda: ["192.168.1.5"])
    link = _link("https://relay.example.com")
    head, _, fields = pairing_link(link, "ABCD2345").partition("#")
    assert head == "https://relay.example.com/pair"  # nothing secret before the #
    got = dict(parse_qsl(fields))
    assert got == {"k": b64(link.identity.public), "c": "ABCD2345", "i": link.identity.room}
    link.direct_online = True
    assert pairing_link(link, "ABCD2345").endswith("&d=192.168.1.5:2")

    alone = _link()
    alone.direct_online = True
    assert pairing_link(alone, "ABCD2345").startswith("jarvis://pair?k=")


def test_qr_matrix_shape() -> None:
    m = qr_matrix(pairing_link(_link("https://relay.example.com"), "ABCD2345"))
    assert len(m) == len(m[0]) >= 29  # version >= 3 plus quiet zone
    assert any(any(row) for row in m)
    assert not any(m[0]) and not any(row[0] for row in m)  # quiet zone is light


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture
def agent(tmp_path, monkeypatch) -> Iterator[tuple[Controller, Any]]:
    from jarvis_desktop.runtime import Runtime

    monkeypatch.setenv("JARVIS_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("JARVIS_PORT", str(_free_port()))
    monkeypatch.setenv("JARVIS_DIRECT", "false")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setattr("jarvis_desktop.security.secrets.get_api_keys", dict)
    settings = Settings.from_env()
    runtime = Runtime(settings, use_fake=True)
    thread = threading.Thread(target=runtime.run, daemon=True)
    thread.start()
    c = Controller(settings, runtime)
    deadline = time.monotonic() + 10
    while c.status() is None:
        assert time.monotonic() < deadline, "agent did not start"
        time.sleep(0.05)
    yield c, runtime
    runtime.request_exit()
    thread.join(timeout=10)
    assert not thread.is_alive()
    assert not (tmp_path / "session.token").exists()


def _pair(port: int, host: str, code: str) -> dict[str, Any]:
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/v1/pair",
        data=json.dumps({"code": code, "device_name": "Test phone"}).encode(),
        method="POST",
        headers={"Content-Type": "application/json", "Host": host},
    )
    with urllib.request.urlopen(req, timeout=5) as resp:  # noqa: S310
        body: dict[str, Any] = json.loads(resp.read())
        return body


def test_window_flow_pair_list_revoke_stop(agent, monkeypatch) -> None:
    c, runtime = agent
    assert c.status()["state"] == "ready"
    with pytest.raises(RuntimeError):
        c.start_pairing()  # a phone could not reach this PC yet

    runtime.link.direct_online = True
    p = c.start_pairing()
    assert p.code in p.link
    # A proxy that somebody runs in front of JARVIS still works.
    runtime.state.public_hostnames = ("pc.example.com",)
    body = _pair(c.settings.port, "pc.example.com", p.code)
    assert body["device_id"] and body["device_secret"]
    devices = c.devices()
    assert [d["name"] for d in devices] == ["Test phone"]

    assert c.revoke(devices[0]["device_id"])
    assert c.devices() == []

    assert c.stop()
    assert c.status()["state"] == "stopped"
    assert c.resume()
    assert c.status()["state"] == "ready"


def test_stop_works_although_the_agent_does_not_answer(agent) -> None:
    """The button is as sure as the keys for STOP: it asks nobody."""
    c, _runtime = agent

    class Silent:
        def stop(self) -> Any:
            raise TimeoutError

    asked, c._client = c._client, Silent()
    try:
        assert c.stop()
    finally:
        c._client = asked
    assert c.status()["state"] == "stopped"
    assert c.resume()


def test_a_spoken_stop_that_failed_is_not_called_stopped(tmp_path) -> None:
    class Refuses:
        def stop(self) -> Any:
            return 500, None

    c = Controller(Settings(data_dir=tmp_path))
    c._client = Refuses()  # type: ignore[assignment]
    with pytest.raises(TalkError):
        _TalkAgent(c).stop()


def test_save_api_key_validates_and_reloads(agent, monkeypatch) -> None:
    c, runtime = agent
    stored: list[str] = []
    monkeypatch.setattr(
        "jarvis_desktop.security.secrets.store_api_key", lambda key, service: stored.append(key)
    )
    monkeypatch.setattr(Controller, "refused", lambda self, service, key: None)
    assert c.save_api_key("short") is not None
    assert c.save_api_key("has spaces in the middle of it ok") is not None
    assert stored == []
    key = "AI" + "z" * 37
    monkeypatch.setattr("jarvis_desktop.security.secrets.get_api_keys", lambda: {"gemini": key})
    told: list[bool] = []
    monkeypatch.setattr(runtime.state, "tell_status", lambda: told.append(True))
    assert c.save_api_key(f"  {key}\n") is None
    assert told == [True]  # the phone's card closes by itself
    assert stored == [key]
    assert runtime.provider is not None
    assert c.status()["planner"] == "configured"


def test_refused_key_is_not_saved(agent, monkeypatch) -> None:
    from jarvis_desktop.ai.openrouter import OpenRouterProvider
    from jarvis_desktop.ai.provider import ProviderError

    c, _ = agent
    stored: list[tuple[str, str]] = []
    monkeypatch.setattr(
        "jarvis_desktop.security.secrets.store_api_key", lambda k, s: stored.append((k, s))
    )
    outcome: list[ProviderError] = [
        ProviderError("OpenRouter rejected the API key", unavailable=True)
    ]

    async def check_key(self: Any) -> None:
        raise outcome[0]

    monkeypatch.setattr(OpenRouterProvider, "check_key", check_key)
    key = "sk-or-v1-" + "a" * 64
    assert "rejected" in c.save_api_key(key)
    assert stored == []
    assert "this kind of key" in c.save_api_key("sk-" + "b" * 60)
    # Being offline says nothing about the key, so it is kept.
    outcome[0] = ProviderError("could not reach OpenRouter", retryable=True)
    assert c.save_api_key(key) is None
    assert stored == [(key, "openrouter")]
