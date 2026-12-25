"""Free models: choosing them, asking them, and falling back. No network is used."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest

from jarvis_desktop.ai.models import AgentDecision, Transcript
from jarvis_desktop.ai.multi import MultiProvider
from jarvis_desktop.ai.openrouter import (
    OpenRouterProvider,
    extract_json,
    free_models,
    parse_decision,
)
from jarvis_desktop.ai.provider import ProviderError
from jarvis_desktop.config import ConfigError, Settings
from jarvis_desktop.key_help import KEY_HELP
from jarvis_desktop.runtime import build_provider
from jarvis_desktop.security import secrets

FREE = {"prompt": "0", "completion": "0"}
SCHEMA = ["response_format", "structured_outputs", "reasoning"]


def model(
    name: str, inputs: list[str], params: list[str] | None = None, **extra: Any
) -> dict[str, Any]:
    return {
        "id": name,
        "pricing": FREE,
        "architecture": {"input_modalities": inputs, "output_modalities": ["text"]},
        "supported_parameters": params or [],
        **extra,
    }


CATALOG = [
    model("acme/blind:free", ["text"], SCHEMA),
    model("acme/seer:free", ["text", "image"], SCHEMA),
    model("acme/listener:free", ["text", "image", "audio"]),
    model("acme/paid", ["text", "image"], SCHEMA, pricing={"prompt": "0.1", "completion": "0"}),
    model("acme/trick:free", ["text"], pricing={"prompt": "0", "completion": "0", "request": "1"}),
    model("~acme/latest:free", ["text"]),
    model("liquid/tiny:free", ["text"]),
    model("acme/singer:free", ["text"], architecture={"output_modalities": ["audio"]}),
]
DONE = '{"status": "done", "summary": "ok"}'


class FakeService:
    """Plays OpenRouter. ``answers`` maps a model id to (status, body) or text."""

    def __init__(self, answers: dict[str, Any]) -> None:
        self.answers = answers
        self.asked: list[dict[str, Any]] = []
        self.key_status = 200

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.url.host == "openrouter.ai"
        assert request.headers["authorization"] == "Bearer sk-or-v1-test"
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": CATALOG})
        if request.url.path.endswith("/key"):
            return httpx.Response(self.key_status, json={"error": {"message": "User not found."}})
        body = json.loads(request.content)
        self.asked.append(body)
        answer = self.answers[body["model"]]
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, str):
            answer = (200, {"choices": [{"message": {"content": answer}}]})
        return httpx.Response(answer[0], json=answer[1])

    @property
    def models(self) -> list[str]:
        return [b["model"] for b in self.asked]


def provider(service: FakeService, **kw: Any) -> OpenRouterProvider:
    return OpenRouterProvider("sk-or-v1-test", transport=httpx.MockTransport(service), **kw)


def failure(status: int, message: str = "x") -> tuple[int, dict[str, Any]]:
    return status, {"error": {"code": status, "message": message}}


def test_only_usable_free_models_are_listed_best_first() -> None:
    assert [m.id for m in free_models(CATALOG)] == [
        "acme/seer:free",
        "acme/listener:free",
        "acme/blind:free",
    ]
    assert free_models(None) == [] and free_models([1, {}, {"id": 3}]) == []


def test_the_screen_goes_to_a_model_that_can_see() -> None:
    service = FakeService({"acme/seer:free": DONE})
    assert asyncio.run(provider(service).decide("task", b"jpg")).status == "done"
    (body,) = service.asked
    assert body["response_format"]["type"] == "json_schema"
    assert [p["type"] for p in body["messages"][1]["content"]] == ["text", "image_url"]
    assert "models" not in body  # no server-side switch to something paid


def test_busy_models_are_skipped_and_a_blind_one_is_told_so() -> None:
    service = FakeService(
        {
            "acme/seer:free": failure(429, "Provider returned error"),
            "acme/listener:free": "I think you should click",
            "acme/blind:free": DONE,
        }
    )
    p = provider(service)
    assert asyncio.run(p.decide("task", b"jpg")).status == "done"
    assert service.models == ["acme/seer:free", "acme/listener:free", "acme/blind:free"]
    (only_text,) = service.asked[-1]["messages"][1]["content"]
    assert "cannot see a picture" in only_text["text"]
    asyncio.run(p.decide("task", b"jpg"))
    assert service.models[3] == "acme/blind:free"  # the ones that failed wait their turn


def test_error_inside_a_200_answer_moves_on() -> None:
    service = FakeService(
        {
            "acme/seer:free": (200, {"error": {"code": 502, "message": "x"}}),
            "acme/listener:free": (200, {"choices": [{"message": {"content": None}}]}),
            "acme/blind:free": DONE,
        }
    )
    assert asyncio.run(provider(service).decide("t", None)).status == "done"


def test_daily_limit_stops_at_once_until_midnight_utc() -> None:
    now = [datetime(2026, 12, 25, 9, 0, tzinfo=UTC)]
    limit = failure(429, "Rate limit exceeded: free-models-per-day")
    service = FakeService({"acme/seer:free": limit})
    p = provider(service, now=lambda: now[0])
    for _ in range(2):
        with pytest.raises(ProviderError, match="used up") as e:
            asyncio.run(p.decide("t", None))
        assert not e.value.retryable
    assert service.models == ["acme/seer:free"]  # no more requests wasted
    now[0] = datetime(2026, 12, 26, 0, 1, tzinfo=UTC)
    service.answers["acme/seer:free"] = DONE
    assert asyncio.run(p.decide("t", None)).status == "done"


def test_privacy_setting_is_explained_even_if_other_models_fail_differently() -> None:
    blocked = failure(404, "No endpoints found matching your data policy (Free model training)")
    service = FakeService(
        {
            "acme/seer:free": blocked,
            "acme/listener:free": failure(503),
            "acme/blind:free": failure(503),
        }
    )
    with pytest.raises(ProviderError, match="privacy settings"):
        asyncio.run(provider(service).decide("t", None))


@pytest.mark.parametrize(("status", "text"), [(401, "rejected"), (402, "negative balance")])
def test_account_problems_do_not_try_every_model(status: int, text: str) -> None:
    service = FakeService({"acme/seer:free": failure(status)})
    with pytest.raises(ProviderError, match=text) as e:
        asyncio.run(provider(service).decide("t", None))
    assert e.value.unavailable and len(service.asked) == 1


def test_offline_is_reported() -> None:
    def offline(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route")

    p = OpenRouterProvider("sk-or-v1-test", transport=httpx.MockTransport(offline))
    with pytest.raises(ProviderError, match="internet connection"):
        asyncio.run(p.decide("t", None))


def test_voice_goes_to_a_model_that_hears() -> None:
    heard = '```json\n{"has_speech": true, "text": "নোটপ্যাড খোলো", "language": "bn"}\n```'
    service = FakeService({"acme/listener:free": heard})
    assert asyncio.run(provider(service).transcribe(b"aac", "audio/mp4")).text == "নোটপ্যাড খোলো"
    part = service.asked[0]["messages"][1]["content"][1]
    assert part["type"] == "input_audio" and part["input_audio"]["format"] == "m4a"
    service.answers["acme/listener:free"] = (
        '{"has_speech": false, "text": "open notepad", "language": "en"}'
    )
    assert asyncio.run(provider(service).transcribe(b"aac", "audio/mp4")).text == ""


def test_voice_without_a_listening_model_says_what_to_do() -> None:
    p = provider(FakeService({}), models=("acme/seer:free",))
    with pytest.raises(ProviderError, match="Type instead"):
        asyncio.run(p.transcribe(b"aac", "audio/mp4"))


def test_paid_models_can_never_be_configured() -> None:
    with pytest.raises(ValueError):
        OpenRouterProvider("k", ("acme/paid",))
    with pytest.raises(ConfigError):
        Settings.from_env({"OPENROUTER_MODELS": "acme/paid"}, settings_file=False)
    s = Settings.from_env(
        {"OPENROUTER_MODELS": "acme/a:free, openrouter/free"}, settings_file=False
    )
    assert s.openrouter_models == ("acme/a:free", "openrouter/free")


def test_check_key() -> None:
    service = FakeService({})
    asyncio.run(provider(service).check_key())
    assert next(iter(asyncio.run(provider(service).check()))) == "acme/seer:free"
    service.key_status = 401
    with pytest.raises(ProviderError, match="rejected"):
        asyncio.run(provider(service).check_key())
    assert not asyncio.run(provider(service).check())["openrouter"]["ok"]


@pytest.mark.parametrize(
    ("text", "tool"),
    [
        (
            '<think>{"status": "x"}</think>{"status":"continue","action":'
            '{"tool":"wait","args_json":{"seconds":1}}}',
            "wait",
        ),
        ('Sure! {"status":"done","summary":"ok","action":null}', None),
        ('{"status":"done","summary":"ok","action":{"tool":""}}', None),
    ],
)
def test_untidy_answers_are_understood(text: str, tool: str | None) -> None:
    d = parse_decision(text)
    assert d is not None
    assert (d.action.tool if d.action else None) == tool
    if d.action:
        assert d.action.args == {"seconds": 1}


def test_nonsense_is_not_a_decision() -> None:
    for text in ("", "no json", "[1]", '{"status": "maybe"}', "{" * 3000):
        assert parse_decision(text) is None
    assert extract_json('{broken {"a": 1}') == {"a": 1}


# --- several services ------------------------------------------------------------


class Stub:
    def __init__(self, name: str, act: Callable[[], Any]) -> None:
        self.name, self.act, self.calls = name, act, 0

    async def decide(
        self, prompt: str, screenshot: bytes | None, closeup: bytes | None = None
    ) -> AgentDecision:
        self.calls += 1
        return self.act()

    async def transcribe(self, audio: bytes, mime: str) -> Transcript:
        self.calls += 1
        return self.act()

    async def check(self) -> dict[str, Any]:
        return {self.name: {"ok": True}}


def fail(message: str, **kw: bool) -> Callable[[], Any]:
    def act() -> Any:
        raise ProviderError(message, **kw)

    return act


def test_second_service_takes_over_and_the_first_gets_a_rest() -> None:
    now = [0.0]
    first = Stub("gemini", fail("busy", retryable=True))
    second = Stub("openrouter", lambda: AgentDecision(status="done"))
    multi = MultiProvider([first, second], clock=lambda: now[0])
    for _ in range(3):
        assert asyncio.run(multi.decide("t", None)).status == "done"
    assert (first.calls, second.calls) == (1, 3)
    now[0] = 1000.0
    asyncio.run(multi.decide("t", None))
    assert first.calls == 2


def test_all_services_failing_reports_every_reason() -> None:
    multi = MultiProvider(
        [
            Stub("gemini", fail("Gemini is busy", retryable=True)),
            Stub("openrouter", fail("key refused", unavailable=True)),
        ]
    )
    with pytest.raises(ProviderError, match="Gemini is busy / key refused") as e:
        asyncio.run(multi.decide("t", None))
    assert e.value.retryable and not e.value.unavailable


def test_build_provider_from_the_saved_keys() -> None:
    s = Settings()
    assert build_provider(s, {}) is None
    assert build_provider(s, {"openrouter": "sk-or-v1-x"}).name == "openrouter"
    both = build_provider(s, {"openrouter": "sk-or-v1-x", "gemini": "AIzaTest"})
    assert both.name == "gemini+openrouter"  # Gemini first: better at voice and Bangla
    assert sum(p.transcribe_budget_s for p in both.providers) < 60  # the phone's patience


# --- keys and their instructions ---------------------------------------------------


@pytest.mark.parametrize(
    ("key", "service"),
    [
        ("sk-or-v1-" + "a" * 64, "openrouter"),
        ("AIza" + "b" * 35, "gemini"),
        ("  AQ." + "c" * 40 + "\n", "gemini"),
        ("sk-" + "d" * 60, None),  # OpenCode, OpenAI
        ("short", None),
        ("two words that are long enough", None),
    ],
)
def test_detect_service(key: str, service: str | None) -> None:
    assert secrets.detect_service(key) == service


def test_every_service_has_instructions() -> None:
    assert set(KEY_HELP) == set(secrets.AI_SERVICES)
    for help_ in KEY_HELP.values():
        assert len(help_.steps) >= 3 and help_.links and help_.note
        assert all(url.startswith("https://") for _, url in help_.links)


def test_keys_are_kept_apart(monkeypatch: pytest.MonkeyPatch) -> None:
    import keyring

    store: dict[str, str] = {}
    monkeypatch.setattr(keyring, "set_password", lambda s, n, v: store.__setitem__(n, v))
    monkeypatch.setattr(keyring, "get_password", lambda s, n: store.get(n))
    monkeypatch.setattr(keyring, "delete_password", lambda s, n: store.pop(n))
    for service in secrets.AI_SERVICES:
        monkeypatch.delenv(secrets.AI_SERVICES[service][1], raising=False)
    secrets.store_api_key("g-key")
    secrets.store_api_key("o-key", "openrouter")
    assert secrets.get_api_keys() == {"gemini": "g-key", "openrouter": "o-key"}
    secrets.delete_api_key("gemini")
    assert secrets.get_api_keys() == {"openrouter": "o-key"}


def test_a_key_that_is_set_in_windows_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    import keyring
    from keyring.errors import PasswordDeleteError

    from jarvis_desktop.config import Settings
    from jarvis_desktop.controller import Controller

    def nothing_there(_service: str, _name: str) -> None:
        raise PasswordDeleteError("not found")

    monkeypatch.setattr(keyring, "get_password", lambda _s, _n: None)
    monkeypatch.setattr(keyring, "delete_password", nothing_there)
    monkeypatch.setenv("GEMINI_API_KEY", "g" * 30)
    problem = Controller(Settings()).remove_api_key("gemini")
    assert problem is not None and "GEMINI_API_KEY" in problem


INVISIBLE = "\u200b"  # web pages put it where a long word may be broken


@pytest.mark.parametrize("start", ["sk-or-v1-", "AIza"])
def test_a_key_copied_with_an_invisible_character(
    start: str, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from jarvis_desktop.controller import Controller

    asked, saved = [], []
    monkeypatch.setattr(Controller, "refused", lambda _c, _s, key: asked.append(key))
    monkeypatch.setattr(secrets, "store_api_key", lambda key, service: saved.append(key))
    key = start + "a" * 40
    c = Controller(Settings(data_dir=tmp_path))
    assert c.save_api_key(f"\ufeff{start}{INVISIBLE}{'a' * 40}{INVISIBLE}") is None
    assert asked == saved == [key]
    assert secrets.get_api_key({"GEMINI_API_KEY": INVISIBLE + key}) == key


def test_a_key_has_no_letters_of_other_alphabets() -> None:
    """They cannot be sent, so asking the service with them crashes."""
    assert secrets.detect_service("sk-or-v1-\u043a\u043b\u044e\u0447" + "a" * 40) is None
    assert secrets.detect_service("AIza" + "\u00fc" * 35) is None
