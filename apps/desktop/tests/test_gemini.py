"""Unit: Gemini adapter request shape, parsing and error handling.

The google-genai client is replaced by a stub; no network call is made. This
does NOT prove the live API accepts these requests (see docs/TEST_REPORT.md).
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest
from google.genai import errors

from jarvis_desktop.ai import gemini as gemini_mod
from jarvis_desktop.ai.gemini import GeminiProvider
from jarvis_desktop.ai.provider import ProviderError


class StubModels:
    def __init__(self, outcomes: list[Any]) -> None:
        self.outcomes = outcomes
        self.calls: list[dict[str, Any]] = []

    async def generate_content(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        item = self.outcomes.pop(0)
        if isinstance(item, Exception):
            raise item
        return SimpleNamespace(text=item)

    async def get(self, model: str) -> Any:
        if model == "missing":
            raise errors.APIError(404, {})
        return SimpleNamespace(display_name=model.upper())


def provider_with(outcomes: list[Any], monkeypatch) -> tuple[GeminiProvider, StubModels]:
    p = GeminiProvider("test-key", "gemini-test", "gemini-test")
    stub = StubModels(outcomes)
    p._client = SimpleNamespace(aio=SimpleNamespace(models=stub))  # type: ignore[assignment]
    monkeypatch.setattr(gemini_mod.asyncio, "sleep", _no_sleep)
    return p, stub


async def _no_sleep(_s: float) -> None:
    return None


def test_decide_parses_json_and_sends_screenshot(monkeypatch) -> None:
    raw = (
        '{"status":"continue","summary":"Opening Chrome","action":{"tool":"open_url",'
        '"args_json":"{\\"app\\":\\"chrome\\",\\"url\\":\\"https://www.google.com/search?q=x\\"}",'
        '"description":"Search"}}'
    )
    p, stub = provider_with([raw], monkeypatch)
    d = asyncio.run(p.decide("prompt", b"\xff\xd8jpeg"))
    assert d.action is not None and d.action.args["app"] == "chrome"
    call = stub.calls[0]
    assert call["model"] == "gemini-test"
    assert call["config"].response_mime_type == "application/json"
    assert call["config"].response_json_schema["required"] == ["status", "summary"]
    assert len(call["contents"]) == 2  # prompt + image part


def test_invalid_model_output_is_an_error(monkeypatch) -> None:
    p, _ = provider_with(['{"status":"explode"}'], monkeypatch)
    with pytest.raises(ProviderError, match="invalid decision"):
        asyncio.run(p.decide("prompt", None))
    p, _ = provider_with(
        [
            '{"status":"continue","summary":"x","action":{"tool":"t",'
            '"args_json":"[1,2]","description":"d"}}'
        ],
        monkeypatch,
    )
    with pytest.raises(ProviderError):
        asyncio.run(p.decide("prompt", None))


def test_rate_limit_is_retried_then_reported(monkeypatch) -> None:
    p, stub = provider_with([errors.APIError(429, {})] * 3, monkeypatch)
    with pytest.raises(ProviderError, match="rate limit") as e:
        asyncio.run(p.decide("prompt", None))
    assert e.value.retryable and len(stub.calls) == 3


def test_transient_error_recovers(monkeypatch) -> None:
    p, stub = provider_with(
        [errors.APIError(503, {}), '{"status":"done","summary":"ok"}'], monkeypatch
    )
    assert asyncio.run(p.decide("prompt", None)).status == "done"
    assert len(stub.calls) == 2


@pytest.mark.parametrize(("code", "msg"), [(401, "API key"), (403, "API key"), (404, "not found")])
def test_auth_and_model_errors_not_retried(monkeypatch, code: int, msg: str) -> None:
    p, stub = provider_with([errors.APIError(code, {})], monkeypatch)
    with pytest.raises(ProviderError, match=msg) as e:
        asyncio.run(p.decide("prompt", None))
    assert e.value.unavailable and len(stub.calls) == 1


def test_transcribe(monkeypatch) -> None:
    p, stub = provider_with(['{"text":"আমার ব্রাউজার খোলো","language":"bn"}'], monkeypatch)
    t = asyncio.run(p.transcribe(b"audio", "audio/mp4"))
    assert t.text == "আমার ব্রাউজার খোলো" and t.language == "bn"
    assert "Bengali script" in stub.calls[0]["config"].system_instruction


def test_check_reports_missing_models(monkeypatch) -> None:
    p, _ = provider_with([], monkeypatch)
    p.transcribe_model = "missing"
    out = asyncio.run(p.check())
    assert out["gemini-test"]["ok"] and not out["missing"]["ok"]


def test_api_key_lookup_prefers_env(monkeypatch) -> None:
    from jarvis_desktop.security import secrets

    assert secrets.get_api_key({"GEMINI_API_KEY": " k "}) == "k"


def test_low_thinking_requested(monkeypatch) -> None:
    p, stub = provider_with(['{"status":"done","summary":"ok"}'], monkeypatch)
    asyncio.run(p.decide("prompt", None))
    assert stub.calls[0]["config"].thinking_config.thinking_level.value == "LOW"


def test_thinking_level_rejected_falls_back(monkeypatch) -> None:
    p, stub = provider_with(
        [errors.APIError(400, {}), '{"status":"done","summary":"ok"}'], monkeypatch
    )
    assert asyncio.run(p.decide("prompt", None)).status == "done"
    assert stub.calls[1]["config"].thinking_config is None
    # Remembered for later requests.
    stub.outcomes.append('{"status":"done","summary":"ok"}')
    asyncio.run(p.decide("prompt", None))
    assert stub.calls[2]["config"].thinking_config is None
