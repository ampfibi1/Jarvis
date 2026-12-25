"""PCs whose Windows settings name a proxy JARVIS cannot speak to, as some VPN programs do."""

from __future__ import annotations

import asyncio
import socket
from pathlib import Path

import pytest

from jarvis_desktop import proxy
from jarvis_desktop.ai.provider import ProviderError
from jarvis_desktop.config import Settings
from jarvis_desktop.link import service
from jarvis_desktop.link.identity import load_identity
from jarvis_desktop.runtime import build_provider

STRANGE = ["socks4://127.0.0.1:1", "socks5://127.0.0.1:1", "http://[bad"]
KEYS = [{"gemini": "g" * 30}, {"openrouter": "sk-or-" + "a" * 40}]


@pytest.fixture(autouse=True)
def nothing_set(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("http", "https", "all", "no", "socks", "ws", "wss"):
        monkeypatch.delenv(f"{name}_proxy", raising=False)
        monkeypatch.delenv(f"{name.upper()}_PROXY", raising=False)


@pytest.fixture
def offline(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """No name is looked up, so nothing leaves this PC."""
    asked: list[str] = []

    def none(host: object, *_a: object, **_k: object) -> None:
        asked.append(str(host))
        raise socket.gaierror("offline")

    monkeypatch.setattr(socket, "getaddrinfo", none)
    return asked


@pytest.mark.parametrize("strange", STRANGE)
@pytest.mark.parametrize("keys", KEYS)
def test_the_ai_is_asked_without_it(
    strange: str, keys: dict[str, str], monkeypatch: pytest.MonkeyPatch, offline: list[str]
) -> None:
    monkeypatch.setenv("HTTPS_PROXY", strange)
    provider = build_provider(Settings(), keys)
    with pytest.raises(ProviderError):  # because it is offline, not because of the proxy
        asyncio.run(provider.check_key())
    assert offline and not any("127.0.0.1" in host for host in offline)


@pytest.mark.parametrize("name", ["HTTPS_PROXY", "SOCKS_PROXY"])
@pytest.mark.parametrize("strange", STRANGE)
def test_the_relay_is_reached_without_it(
    name: str,
    strange: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    offline: list[str],
) -> None:
    monkeypatch.setenv(name, strange)
    link = service.LinkService(
        load_identity(tmp_path), "127.0.0.1:1", relay="https://relay.example"
    )

    async def go() -> None:
        job = asyncio.create_task(link._stay_at_relay())
        await asyncio.sleep(0.5)
        assert not job.done()
        job.cancel()

    asyncio.run(go())
    assert "relay.example" in offline


def test_an_http_proxy_is_used(monkeypatch: pytest.MonkeyPatch) -> None:
    assert proxy.usable() and proxy.proxy_for("https://relay.example") is None
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.example:8080")
    monkeypatch.setenv("SOCKS_PROXY", "socks5://other.example:1080")  # both, as VPNs do
    assert proxy.usable()
    assert proxy.proxy_for("https://relay.example") == "http://proxy.example:8080"
    assert proxy.proxy_for("http://192.168.1.5:9000") is None
    monkeypatch.setenv("NO_PROXY", "relay.example")
    assert proxy.proxy_for("https://relay.example") is None
