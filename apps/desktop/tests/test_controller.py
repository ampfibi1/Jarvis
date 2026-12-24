"""The logic behind the JARVIS window, against a real agent running in a thread."""

from __future__ import annotations

import json
import socket
import threading
import time
import urllib.request
from collections.abc import Iterator
from typing import Any

import pytest

from jarvis_desktop.config import Settings
from jarvis_desktop.controller import (
    Controller,
    pairing_link,
    parse_pairing_link,
    qr_matrix,
)


def test_pairing_link_round_trip() -> None:
    link = pairing_link("https://my-pc.tail1234.ts.net", "ABCD2345")
    assert link.startswith("jarvis://pair?u=https%3A%2F%2F")
    assert parse_pairing_link(link) == ("https://my-pc.tail1234.ts.net", "ABCD2345")
    assert parse_pairing_link("jarvis://pair?u=http%3A%2F%2Fx&c=A") is None
    assert parse_pairing_link("https://evil.example/pair?u=x&c=y") is None


def test_qr_matrix_shape() -> None:
    m = qr_matrix(pairing_link("https://my-pc.tail1234.ts.net", "ABCD2345"))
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
    assert c.public_url is None
    assert c.start_pairing().link is None  # no remote address yet

    c.set_public_hostname("My-PC.tail1234.ts.net")
    assert c.public_url == "https://my-pc.tail1234.ts.net"
    assert runtime.state.public_hostnames == ("my-pc.tail1234.ts.net",)
    assert Settings.from_env().public_hostnames == ("my-pc.tail1234.ts.net",)  # persisted

    p = c.start_pairing()
    assert parse_pairing_link(p.link or "") == ("https://my-pc.tail1234.ts.net", p.code)
    # The phone arrives through Tailscale Serve with the public Host header.
    body = _pair(c.settings.port, "my-pc.tail1234.ts.net", p.code)
    assert body["device_id"] and body["device_secret"]
    devices = c.devices()
    assert [d["name"] for d in devices] == ["Test phone"]

    assert c.revoke(devices[0]["device_id"])
    assert c.devices() == []

    assert c.stop()
    assert c.status()["state"] == "stopped"
    assert c.resume()
    assert c.status()["state"] == "ready"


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
    assert c.save_api_key(f"  {key}\n") is None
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
    assert "OpenCode" in c.save_api_key("sk-" + "b" * 60)
    # Being offline says nothing about the key, so it is kept.
    outcome[0] = ProviderError("could not reach OpenRouter", retryable=True)
    assert c.save_api_key(key) is None
    assert stored == [(key, "openrouter")]
