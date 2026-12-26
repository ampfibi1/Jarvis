"""Claude, OpenAI, Grok and other paid services: with invented answers, never a real key."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import httpx2
import pytest

from jarvis_desktop import languages
from jarvis_desktop.ai.claude import ClaudeProvider
from jarvis_desktop.ai.compatible import GROK_API, OPENAI_API, CompatibleProvider, other_service
from jarvis_desktop.ai.models import DECISION_RESPONSE_SCHEMA, strict
from jarvis_desktop.ai.multi import MultiProvider
from jarvis_desktop.ai.provider import ProviderError
from jarvis_desktop.config import ConfigError, Settings, write_setting
from jarvis_desktop.controller import PAID_MODELS, Controller
from jarvis_desktop.key_help import KEY_HELP, OTHER_ADDRESSES
from jarvis_desktop.runtime import build_provider
from jarvis_desktop.security import secrets

# With a strict schema, the fields that are not needed come as null.
_UNUSED = dict.fromkeys(DECISION_RESPONSE_SCHEMA["properties"])
DONE = json.dumps({**_UNUSED, "status": "done", "summary": "Done."})
KEY = "k" * 40


def objects(schema: Any) -> list[dict[str, Any]]:
    """Every object in a JSON schema."""
    if isinstance(schema, list):
        return [o for part in schema for o in objects(part)]
    if not isinstance(schema, dict):
        return []
    found = [schema] if schema.get("type") == "object" else []
    return found + [o for part in schema.values() for o in objects(part)]


def test_the_schema_names_every_field_and_allows_no_other() -> None:
    made = strict(DECISION_RESPONSE_SCHEMA)
    assert objects(made)
    for o in objects(made):
        assert o["additionalProperties"] is False
        assert o["required"] == list(o["properties"])
    text = json.dumps(made)
    assert "nullable" not in text and "propertyOrdering" not in text  # answered with a 400


# --- Claude --------------------------------------------------------------------------


class FakeClaude:
    """Anthropic's servers, behind the real SDK."""

    def __init__(self, *answers: tuple[int, dict[str, Any]]) -> None:
        self.answers = list(answers)
        self.asked: list[httpx2.Request] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.asked.append(request)
        status, body = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        return httpx2.Response(status, json=body)

    def provider(self, model: str = "claude-opus-5-6") -> ClaudeProvider:
        client = httpx2.AsyncClient(transport=httpx2.MockTransport(self))
        return ClaudeProvider("sk-ant-test", model, http_client=client)


def message(*texts: str, stop: str = "end_turn") -> tuple[int, dict[str, Any]]:
    return 200, {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "claude-opus-5-6",
        "content": [
            {"type": "thinking", "thinking": "", "signature": "x"},
            *({"type": "text", "text": t} for t in texts),
        ],
        "stop_reason": stop,
        "stop_sequence": None,
        "usage": {"input_tokens": 1, "output_tokens": 1},
    }


def refused(status: int, kind: str, text: str) -> tuple[int, dict[str, Any]]:
    return status, {"type": "error", "error": {"type": kind, "message": text}}


def test_claude_sees_the_screen_and_answers() -> None:
    service = FakeClaude(message(DONE))
    decision = asyncio.run(service.provider().decide("open notepad", b"jpeg", b"closer"))
    assert decision.status == "done"
    request = service.asked[0]
    assert request.url.host == "api.anthropic.com"
    assert request.headers["authorization"] == "Bearer sk-ant-test"
    body = json.loads(request.content)
    kinds = [part["type"] for part in body["messages"][0]["content"]]
    assert kinds == ["image", "image", "text"]
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert body["fallbacks"] == "default"
    assert "temperature" not in body and "thinking" not in body  # both answered with a 400


def test_the_cheapest_claude_has_no_fallback() -> None:
    service = FakeClaude(message(DONE))
    asyncio.run(service.provider("claude-haiku-5-5").decide("x", None))
    assert "fallbacks" not in json.loads(service.asked[0].content)


def test_an_answer_that_broke_off_is_asked_for_again() -> None:
    service = FakeClaude(message('{"status": "comp', stop="max_tokens"), message(DONE))
    assert asyncio.run(service.provider().decide("x", None)).status == "done"
    # The answer looks complete, but Claude itself says it is not to be used.
    service = FakeClaude(message(DONE, stop="schema_enforcement_failed"))
    with pytest.raises(ProviderError, match="invalid decision"):
        asyncio.run(service.provider().decide("x", None))
    assert len(service.asked) == 2


@pytest.mark.parametrize(
    ("answer", "text", "unavailable"),
    [
        (refused(401, "authentication_error", "invalid x-api-key"), "rejected the API key", True),
        (
            refused(400, "invalid_request_error", "Your credit balance is too low"),
            "no credit left",
            True,
        ),
        (refused(404, "not_found_error", "model: x"), "has no model claude-opus-5-6", False),
        (message("", stop="refusal"), "declined", False),
    ],
)
def test_what_went_wrong_with_claude(
    answer: tuple[int, dict[str, Any]], text: str, unavailable: bool
) -> None:
    with pytest.raises(ProviderError, match=text) as e:
        asyncio.run(FakeClaude(answer).provider().decide("x", None))
    assert e.value.unavailable is unavailable


def test_a_key_is_checked_without_paying() -> None:
    model = {"id": "claude-opus-5-6", "type": "model", "display_name": "x", "created_at": "2026"}
    service = FakeClaude((200, model))
    asyncio.run(service.provider().check_key())
    assert service.asked[0].method == "GET"
    with pytest.raises(ProviderError, match="rejected"):
        asyncio.run(FakeClaude(refused(401, "authentication_error", "x")).provider().check_key())


def test_the_window_does_not_wait_for_the_sdk(monkeypatch: pytest.MonkeyPatch) -> None:
    """Loading it takes seconds, also when JARVIS starts."""
    import threading

    began, go_on = threading.Event(), threading.Event()
    real = ClaudeProvider.connect

    def slow(self: ClaudeProvider) -> Any:
        began.set()
        assert go_on.wait(10)
        return real(self)

    monkeypatch.setattr(ClaudeProvider, "connect", slow)
    p = build_provider(Settings(), {"claude": KEY})  # comes back although it is not loaded
    assert p is not None and began.wait(10)
    go_on.set()


# --- OpenAI, Grok and others ---------------------------------------------------------


Answer = Callable[[httpx.Request], httpx.Response]


def compatible(answer: Answer, service: Any = OPENAI_API) -> CompatibleProvider:
    return CompatibleProvider(service, KEY, "some-model", httpx.MockTransport(answer))


def chat(text: str) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": text}}]})


def error(status: int, text: str) -> httpx.Response:
    return httpx.Response(status, json={"error": {"message": text}})


def test_openai_sees_the_screen_and_answers() -> None:
    asked: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        return chat(DONE)

    assert asyncio.run(compatible(answer).decide("x", b"jpeg")).status == "done"
    assert str(asked[0].url) == "https://api.openai.com/v1/chat/completions"
    assert asked[0].headers["authorization"] == f"Bearer {KEY}"
    body = json.loads(asked[0].content)
    assert body["response_format"]["json_schema"]["strict"] is True
    assert [p["type"] for p in body["messages"][1]["content"]] == ["text", "image_url"]


def test_what_a_model_does_not_know_is_left_out_from_then_on() -> None:
    """An older or simpler service: no new names of fields, no schema, no pictures."""
    asked: list[dict[str, Any]] = []

    def answer(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        asked.append(body)
        for field in ("max_completion_tokens", "reasoning_effort", "response_format"):
            if field in body:
                return error(400, f"Unsupported parameter: '{field}'")
        if len(body["messages"][1]["content"]) > 1:
            return error(400, "this model does not support image input")
        return chat(f"```json\n{DONE}\n```")

    p = compatible(answer, other_service("https://api.example.com/v1"))
    assert asyncio.run(p.decide("x", b"jpeg")).status == "done"
    assert "max_tokens" in asked[-1]
    before = len(asked)
    asyncio.run(p.decide("x", b"jpeg"))
    assert len(asked) == before + 1  # it remembers


def test_a_refusal_for_another_reason_changes_nothing() -> None:
    broken = True

    def answer(request: httpx.Request) -> httpx.Response:
        return error(400, "bad day") if broken else chat(DONE)

    p = compatible(answer)
    with pytest.raises(ProviderError, match="API error 400"):
        asyncio.run(p.decide("x", b"jpeg"))
    broken = False
    assert p._sees and "response_format" in p._extras
    assert asyncio.run(p.decide("x", b"jpeg")).status == "done"


def test_one_refused_picture_does_not_make_it_blind() -> None:
    asked: list[dict[str, Any]] = []

    def answer(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        asked.append(body)
        pictures = len(body["messages"][1]["content"]) - 1
        if len(asked) > 1 and pictures and refusing:
            return error(400, "Your input image may contain content that is not allowed")
        return chat(DONE)

    refusing = True
    p = compatible(answer)
    asyncio.run(p.decide("x", b"jpeg"))
    assert asyncio.run(p.decide("x", b"jpeg")).status == "done"  # without that picture
    refusing = False
    asyncio.run(p.decide("x", b"jpeg"))
    assert len(asked[-1]["messages"][1]["content"]) == 2 and "response_format" in asked[-1]


@pytest.mark.parametrize(
    ("status", "text", "said", "unavailable"),
    [
        (401, "Incorrect API key provided", "OpenAI rejected the API key", True),
        (400, "Incorrect API key provided: xa***", "OpenAI rejected the API key", True),
        (429, "You exceeded your current quota", "no credit left", True),
        (402, "Insufficient Balance", "no credit left", True),
        (429, "Too many requests", "limit for this key", False),
        (429, "Rate limit reached. To raise it, add a card: /account/billing", "limit for", False),
        (404, "no such model", "has no model some-model", False),
        (500, "oops", "API error 500", False),
    ],
)
def test_what_went_wrong(status: int, text: str, said: str, unavailable: bool) -> None:
    with pytest.raises(ProviderError, match=said) as e:
        asyncio.run(compatible(lambda _r: error(status, text)).decide("x", None))
    assert e.value.unavailable is unavailable
    assert KEY not in str(e.value)


@pytest.mark.parametrize(
    ("service", "path", "answer"),
    [
        (OPENAI_API, "/v1/audio/transcriptions", {"text": " hola ", "languages": [{"code": "es"}]}),
        (GROK_API, "/v1/stt", {"text": "hola", "language": "es", "duration": 1.0}),
    ],
)
def test_voice(service: Any, path: str, answer: dict[str, Any]) -> None:
    asked: list[httpx.Request] = []

    def reply(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        return httpx.Response(200, json=answer)

    heard = asyncio.run(compatible(reply, service).transcribe(b"sound", "audio/mp4", "es"))
    assert (heard.has_speech, heard.text, heard.language) == (True, "hola", "es")
    assert asked[0].url.path == path
    sent = asked[0].content
    fields = [part.split(b'"')[1] for part in sent.split(b"form-data; name=")[1:]]
    assert fields[-1] == b"file" and len(fields) == 2  # xAI wants the file last


def test_silence_is_not_a_command() -> None:
    p = compatible(lambda _r: httpx.Response(200, json={"text": "  "}))
    assert asyncio.run(p.transcribe(b"x", "audio/wav")).has_speech is False


def test_the_models_of_a_service() -> None:
    names = {"data": [{"id": "text-embedding"}, {"id": "plain"}, {"id": "llava-vision"}]}
    p = compatible(lambda _r: httpx.Response(200, json=names))
    assert asyncio.run(p.models()) == ["llava-vision", "plain"]
    p = compatible(lambda _r: httpx.Response(200, json=[{"id": "bare"}]))
    assert asyncio.run(p.models()) == ["bare"]


def test_a_wrong_key_is_noticed_where_the_list_is_public() -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/key":
            return error(401, "User not found.")
        return httpx.Response(200, json={"data": [{"id": "m"}]})

    with pytest.raises(ProviderError, match="rejected"):
        asyncio.run(compatible(answer, other_service("https://openrouter.ai/api/v1")).models())


# --- which one is asked --------------------------------------------------------------


def test_the_paid_ones_come_first_and_gemini_listens() -> None:
    s = Settings(other_ai=("https://api.example.com/v1", "m"))
    keys = {name: KEY for name in ("gemini", "openrouter", "claude", "openai", "grok", "other")}
    p = build_provider(s, keys)
    assert isinstance(p, MultiProvider)
    assert p.name == "claude+openai+grok+other+gemini+openrouter"
    listeners = [one for one in p.providers if getattr(one, "can_listen", True)]
    assert sum(one.transcribe_budget_s for one in listeners) < 60  # the phone's patience


def test_claude_alone_cannot_listen_and_says_so() -> None:
    p = build_provider(Settings(), {"claude": KEY})
    assert p is not None and p.can_listen is False
    with pytest.raises(ProviderError, match="Claude cannot listen"):
        asyncio.run(p.transcribe(b"x", "audio/mp4"))
    both = build_provider(Settings(), {"claude": KEY, "gemini": KEY})
    assert both is not None and both.can_listen is True


def test_voice_never_goes_to_one_that_cannot_hear() -> None:
    class One:
        def __init__(self, name: str, hears: bool) -> None:
            self.name, self.can_listen, self.asked = name, hears, 0

        async def transcribe(self, *_a: Any) -> str:
            self.asked += 1
            return self.name

    claude, grok, gemini = One("claude", False), One("grok", True), One("gemini", True)
    p = MultiProvider([claude, grok, gemini])  # type: ignore[list-item]
    assert asyncio.run(p.transcribe(b"x", "audio/mp4")) == "gemini"
    assert claude.asked == grok.asked == 0


# --- keys and settings ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("key", "page", "service"),
    [
        ("sk-ant-api03-" + "a" * 60, None, "claude"),
        ("sk-ant-api03-" + "a" * 60, "openai", "claude"),  # pasted on the wrong page
        ("sk-proj-" + "a" * 60, None, "openai"),
        ("xai-" + "a" * 60, "claude", "grok"),
        ("sk-" + "a" * 48, "openai", "openai"),  # an old one: only the page tells
        ("sk-" + "a" * 48, "gemini", None),
        ("AIza" + "b" * 35, "claude", "gemini"),
    ],
)
def test_whose_key_it_is(key: str, page: str | None, service: str | None) -> None:
    assert secrets.detect_service(key, page) == service


def test_the_offered_models_can_be_configured(tmp_path: Path) -> None:
    env = {"JARVIS_DATA_DIR": str(tmp_path)}
    for service, name in PAID_MODELS.items():
        models = [m for m, _what in KEY_HELP[service].models]
        assert getattr(Settings(), name.lower()) == models[0]  # the recommended one
        for m in models:
            write_setting(tmp_path, name, m)
            assert getattr(Settings.from_env(env), name.lower()) == m


def test_what_belongs_to_other_programs_is_left_alone(
    store: dict[str, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Many PCs have these for other programs. Using them would cost money unasked."""
    for name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "XAI_API_KEY"):
        monkeypatch.setenv(name, KEY)
    assert secrets.get_api_keys() == {}
    env = {"JARVIS_DATA_DIR": str(tmp_path), "OPENAI_MODEL": "some thing/else"}
    assert Settings.from_env(env).openai_model == Settings().openai_model
    monkeypatch.setenv("JARVIS_OPENAI_KEY", KEY)
    assert secrets.get_api_keys() == {"openai": KEY}


def test_the_key_only_goes_to_an_encrypted_address() -> None:
    for url in OTHER_ADDRESSES:
        env = {"JARVIS_OTHER_AI_URL": url, "JARVIS_OTHER_AI_MODEL": "vendor/model"}
        assert Settings.from_env(env, settings_file=False).other_ai == (url, "vendor/model")
    for url in ("http://api.example.com/v1", "http://192.168.1.4/v1", "example", ""):
        env = {"JARVIS_OTHER_AI_URL": url, "JARVIS_OTHER_AI_MODEL": "m"}
        with pytest.raises(ConfigError):
            Settings.from_env(env, settings_file=False)


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    import keyring

    kept: dict[str, str] = {}
    monkeypatch.setattr(keyring, "set_password", lambda _s, n, v: kept.__setitem__(n, v))
    monkeypatch.setattr(keyring, "get_password", lambda _s, n: kept.get(n))
    monkeypatch.setattr(keyring, "delete_password", lambda _s, n: kept.pop(n))
    for _title, variable, _name in secrets.AI_SERVICES.values():
        monkeypatch.delenv(variable, raising=False)
    return kept


def test_a_paid_key_with_its_model(
    store: dict[str, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    c = Controller(Settings(data_dir=tmp_path))
    monkeypatch.setattr(Controller, "refused", lambda *_a: None)
    key = "sk-ant-" + "a" * 50
    assert c.save_api_key(key, "claude", "claude-sonnet-5-6") is None
    assert store == {"anthropic_api_key": key}
    env = {"JARVIS_DATA_DIR": str(tmp_path)}
    assert Settings.from_env(env).claude_model == "claude-sonnet-5-6"
    # Another model later, without the key.
    assert c.save_api_key("", "claude", "claude-opus-5-6") is None
    assert Settings.from_env(env).claude_model == "claude-opus-5-6"
    assert store == {"anthropic_api_key": key}
    assert c.save_api_key("", "openai", "gpt-6.2-sol") is not None  # none is saved there


def test_another_service(
    store: dict[str, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[tuple[str, str]] = []

    async def models(self: CompatibleProvider) -> list[str]:
        asked.append((self.service.url, self._key))
        return ["m1"]

    monkeypatch.setattr(CompatibleProvider, "models", models)
    c = Controller(Settings(data_dir=tmp_path))
    url = "https://api.example.com/v1"
    assert c.save_other_ai(url, KEY, "") is not None
    assert c.save_other_ai("http://api.example.com/v1", KEY, "m1") is not None
    assert c.save_other_ai(url, "schl\u00fcssel-" + KEY, "m1") is not None
    assert c.save_other_ai(url, "two words " + KEY, "m1") is not None
    assert store == {} and asked == []
    assert c.save_other_ai(url + "/", KEY, "m1") is None
    assert store == {"other_api_key": KEY}
    env = {"JARVIS_DATA_DIR": str(tmp_path)}
    assert Settings.from_env(env).other_ai == (url, "m1")
    # The saved key is for this address and never sent to another one.
    asked.clear()
    assert c.other_models(url, "") == ["m1"]
    assert c.save_other_ai("https://evil.example/v1", "", "m1") is not None
    assert asked == [(url, KEY)]
    assert c.remove_api_key("other") is None
    assert store == {} and Settings.from_env(env).other_ai is None


def test_a_refused_key_of_another_service_is_not_saved(
    store: dict[str, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def models(self: CompatibleProvider) -> list[str]:
        raise self._error(401, None)

    monkeypatch.setattr(CompatibleProvider, "models", models)
    c = Controller(Settings(data_dir=tmp_path))
    problem = c.save_other_ai("https://api.example.com/v1", KEY, "m1")
    assert problem == "api.example.com rejected the API key"
    assert store == {} and c.settings.other_ai is None


def test_what_several_services_said_is_translated() -> None:
    languages.use("es")
    try:
        text = languages.said("OpenAI rejected the API key / Claude request timed out")
        assert text == "OpenAI rechazó la clave / Claude tardó demasiado"
    finally:
        languages.use("")
