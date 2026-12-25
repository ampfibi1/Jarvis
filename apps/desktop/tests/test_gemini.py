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


def provider_with(
    outcomes: list[Any], monkeypatch, fallback: tuple[str, ...] = ()
) -> tuple[GeminiProvider, StubModels]:
    p = GeminiProvider("test-key", "gemini-test", "gemini-test", fallback)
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
    p, stub = provider_with(['{"status":"explode"}'] * 2, monkeypatch)
    with pytest.raises(ProviderError, match="invalid decision"):
        asyncio.run(p.decide("prompt", None))
    assert len(stub.calls) == 2  # asked once more, then gave up
    p, _ = provider_with(
        [
            '{"status":"continue","summary":"x","action":{"tool":"t",'
            '"args_json":"[1,2]","description":"d"}}'
        ]
        * 2,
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


def level(call: dict[str, Any]) -> str | None:
    cfg = call["config"].thinking_config
    return cfg.thinking_level.value if cfg else None


OK = '{"status":"done","summary":"ok"}'
HEARD = '{"has_speech":true,"text":"open notepad","language":"en"}'


def test_rejected_thinking_level_steps_down_and_is_remembered(monkeypatch) -> None:
    # gemini-3.8-flash: "Thinking level MINIMAL is not supported for this model".
    p, stub = provider_with([errors.APIError(400, {}), HEARD, HEARD, OK], monkeypatch)
    assert asyncio.run(p.transcribe(b"a", "audio/mp4")).text == "open notepad"
    assert [level(c) for c in stub.calls] == ["MINIMAL", "LOW"]
    asyncio.run(p.transcribe(b"a", "audio/mp4"))
    assert level(stub.calls[2]) == "LOW"
    # A level refused for voice must not slow planning down.
    asyncio.run(p.decide("prompt", None))
    assert level(stub.calls[3]) == "LOW"


def test_model_without_thinking_levels(monkeypatch) -> None:
    p, stub = provider_with([errors.APIError(400, {}), OK], monkeypatch)
    assert asyncio.run(p.decide("prompt", None)).status == "done"
    assert [level(c) for c in stub.calls] == ["LOW", None]


@pytest.mark.parametrize("failure", [errors.APIError(503, {}), TimeoutError(), OSError("dns")])
def test_overloaded_model_falls_back_at_once(monkeypatch, failure: Exception) -> None:
    p, stub = provider_with([failure, OK, OK], monkeypatch, ("gemini-lite",))
    assert asyncio.run(p.decide("prompt", None)).status == "done"
    assert [c["model"] for c in stub.calls] == ["gemini-test", "gemini-lite"]
    # The next step does not wait for the overloaded model again...
    asyncio.run(p.decide("prompt", None))
    assert stub.calls[2]["model"] == "gemini-lite"
    # ...but it is preferred once the cooldown is over.
    p._cooldown.clear()
    stub.outcomes.append(OK)
    asyncio.run(p.decide("prompt", None))
    assert stub.calls[3]["model"] == "gemini-test"


def test_missing_fallback_model_is_skipped(monkeypatch) -> None:
    p, stub = provider_with(
        [errors.APIError(503, {}), errors.APIError(404, {}), OK], monkeypatch, ("gone", "lite")
    )
    assert asyncio.run(p.decide("prompt", None)).status == "done"
    assert [c["model"] for c in stub.calls] == ["gemini-test", "gone", "lite"]


def test_gives_up_within_the_budget(monkeypatch) -> None:
    now = [0.0]
    p, stub = provider_with([], monkeypatch, ("lite",))
    p._clock = lambda: now[0]

    async def hang(**kwargs: Any) -> Any:
        stub.calls.append(kwargs)
        now[0] += gemini_mod.ATTEMPT_TIMEOUT_S
        raise TimeoutError

    monkeypatch.setattr(stub, "generate_content", hang)
    with pytest.raises(ProviderError, match="timed out"):
        asyncio.run(p.transcribe(b"a", "audio/mp4"))
    # Each stub call "takes" the full 25 s; the phone itself gives up after 60 s.
    assert len(stub.calls) == 2 and now[0] < 60


def test_bad_key_reported_as_such(monkeypatch) -> None:
    # Google answers 400 INVALID_ARGUMENT, not 401, for a mistyped key.
    err = errors.APIError(400, {"error": {"message": "API key not valid.", "code": 400}})
    p, stub = provider_with([err], monkeypatch, ("lite",))
    with pytest.raises(ProviderError, match="API key") as e:
        asyncio.run(p.decide("prompt", None))
    assert e.value.unavailable and len(stub.calls) == 1


def test_silence_never_becomes_a_command(monkeypatch) -> None:
    raw = '{"has_speech":false,"text":"play a song on YouTube","language":"en"}'
    p, _ = provider_with([raw], monkeypatch)
    assert asyncio.run(p.transcribe(b"a", "audio/mp4")).text == ""


def test_long_descriptions_are_shortened_not_rejected(monkeypatch) -> None:
    import json

    raw = json.dumps(
        {
            "status": "continue",
            "summary": "s" * 900,
            "action": {"tool": "mouse_move", "args_json": "{}", "description": "d" * 300},
        }
    )
    p, _ = provider_with([raw], monkeypatch)
    d = asyncio.run(p.decide("prompt", None))
    assert len(d.summary) == 900 and d.action is not None and len(d.action.description) == 200


def test_hanging_model_is_left_early_when_a_backup_exists(monkeypatch) -> None:
    p, stub = provider_with([], monkeypatch, ("lite",))
    monkeypatch.setattr(gemini_mod, "QUICK_TIMEOUT_S", 0.05)

    async def answer(**kwargs: Any) -> Any:
        stub.calls.append(kwargs)
        if kwargs["model"] == "gemini-test":
            await asyncio.Event().wait()  # never answers
        return SimpleNamespace(text=OK)

    monkeypatch.setattr(stub, "generate_content", answer)
    assert asyncio.run(p.decide("prompt", None)).status == "done"
    assert [c["model"] for c in stub.calls] == ["gemini-test", "lite"]


def test_empty_fields_are_as_good_as_missing_ones(monkeypatch) -> None:
    raw = '{"status":"done","summary":"ok","evidence":null,"action":null,"notes":null}'
    p, stub = provider_with([raw], monkeypatch)
    assert asyncio.run(p.decide("prompt", None)).status == "done"
    p, stub = provider_with([raw.replace('"action":null', '"action":{}')], monkeypatch)
    assert asyncio.run(p.decide("prompt", None)).status == "done"
    assert len(stub.calls) == 1
