"""The user's own AI: settings, what is sent to it, and that nothing goes elsewhere."""

from __future__ import annotations

import asyncio
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import httpx
import pytest

from jarvis_desktop.ai.fake import ScriptedProvider
from jarvis_desktop.ai.local import LocalProvider, OwnAiFirst, chat_models, find_servers
from jarvis_desktop.ai.models import Transcript
from jarvis_desktop.ai.provider import ProviderError
from jarvis_desktop.config import ConfigError, Settings, validate_local_ai_url
from jarvis_desktop.controller import Controller
from jarvis_desktop.runtime import build_provider

URL = "http://127.0.0.1:11434/v1"
DONE = json.dumps({"status": "done", "summary": "ok"})


def answer(text: str, **more: Any) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": text}}], **more})


class Server:
    """Plays an AI server; ``replies`` are given in order, the last one for ever."""

    def __init__(self, *replies: httpx.Response) -> None:
        self.replies = list(replies)
        self.bodies: list[dict[str, Any]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(200, json={"data": [{"id": "gemma3:12b"}]})
        self.bodies.append(json.loads(request.content))
        return self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]

    def provider(self) -> LocalProvider:
        return LocalProvider(URL, "gemma3:12b", httpx.MockTransport(self))

    def pictures(self) -> list[int]:
        return [len(b["messages"][1]["content"]) - 1 for b in self.bodies]


def decide(p: Any, *pictures: bytes) -> Any:
    shot, close = (*pictures, None, None)[:2]
    return asyncio.run(p.decide("task", shot, close))


@pytest.mark.parametrize(
    "url",
    [
        URL,
        "http://localhost:1234/v1/",
        "http://192.168.1.20:11434/v1",
        "http://[::1]:8080/v1",
        "https://ai.example.com/v1",
    ],
)
def test_good_addresses(url: str) -> None:
    assert validate_local_ai_url(url) == url.rstrip("/")


@pytest.mark.parametrize(
    "url",
    [
        "http://ai.example.com/v1",
        "http://8.8.8.8/v1",
        "ftp://127.0.0.1/v1",
        "http://user:pw@127.0.0.1/v1",
        "http://127.0.0.1:99999/v1",
        "http://127.0.0.1/v1?key=1",
        "localhost:11434",
        "",
    ],
)
def test_bad_addresses(url: str) -> None:
    with pytest.raises(ConfigError):
        validate_local_ai_url(url)


def test_address_and_model_belong_together() -> None:
    env = {"JARVIS_LOCAL_AI_URL": URL}
    with pytest.raises(ConfigError, match="together"):
        Settings.from_env(env, settings_file=False)
    s = Settings.from_env({**env, "JARVIS_LOCAL_AI_MODEL": "gemma3:12b"}, settings_file=False)
    assert s.local_ai == (URL, "gemma3:12b")
    assert Settings.from_env({}, settings_file=False).local_ai is None


def test_sends_both_pictures_and_the_schema() -> None:
    server = Server(answer(DONE))
    assert decide(server.provider(), b"screen", b"closeup").status == "done"
    assert server.pictures() == [2]
    assert server.bodies[0]["response_format"]["type"] == "json_schema"


def test_remembers_that_a_model_is_blind() -> None:
    refused = httpx.Response(400, json={"error": {"message": "does not support image input"}})
    server = Server(refused, answer(DONE))
    p = server.provider()
    assert decide(p, b"screen").status == "done"
    assert decide(p, b"screen").status == "done"
    assert server.pictures() == [1, 0, 0]
    assert "cannot see a picture" in server.bodies[1]["messages"][1]["content"][0]["text"]


def test_server_without_schemas_still_works() -> None:
    server = Server(httpx.Response(400, json={"error": "response_format"}), answer(DONE))
    assert decide(server.provider(), b"screen").status == "done"
    assert "response_format" not in server.bodies[1] and server.pictures() == [1, 1]


def test_an_unreadable_answer_is_asked_for_once_more() -> None:
    server = Server(answer("hm"), answer(f"```json\n{DONE}\n```"))
    assert decide(server.provider()).status == "done"
    hopeless = Server(answer("hm"))
    with pytest.raises(ProviderError, match="larger model"):
        decide(hopeless.provider())
    assert len(hopeless.bodies) == 2


def test_says_when_the_question_was_cut_off() -> None:
    p = Server(answer(DONE, usage={"prompt_tokens": 4096})).provider()
    with pytest.raises(ProviderError, match="larger context"):
        asyncio.run(p.decide("x" * 60_000, None))


@pytest.mark.parametrize(
    ("reply", "words"),
    [
        (httpx.Response(404, json={}), "does not have the model"),
        (httpx.Response(500, json={}), "error 500"),
    ],
)
def test_problems_are_explained(reply: httpx.Response, words: str) -> None:
    with pytest.raises(ProviderError, match=words):
        decide(Server(reply).provider(), b"screen")


def test_says_when_the_program_is_not_running() -> None:
    def refuse(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    p = LocalProvider(URL, "gemma3:12b", httpx.MockTransport(refuse))
    with pytest.raises(ProviderError, match="start Ollama"):
        decide(p)
    assert asyncio.run(p.check())["gemma3:12b"]["ok"] is False
    assert asyncio.run(find_servers(httpx.MockTransport(refuse))) == []


def test_finds_running_servers_and_puts_seeing_models_first() -> None:
    body = {"data": [{"id": "llama3.2:3b"}, {"id": "nomic-embed-text"}, {"id": "qwen2.5vl:7b"}, 1]}
    assert chat_models(body) == ["qwen2.5vl:7b", "llama3.2:3b"]

    def serve(request: httpx.Request) -> httpx.Response:
        if request.url.port != 11434:
            raise httpx.ConnectError("refused")
        return httpx.Response(200, json=body)

    found = asyncio.run(find_servers(httpx.MockTransport(serve)))
    assert found == [("Ollama", URL, ["qwen2.5vl:7b", "llama3.2:3b"])]


def test_the_screen_never_goes_online_when_the_own_ai_fails() -> None:
    online = ScriptedProvider(transcript=Transcript(text="hello", language="en"))
    p = OwnAiFirst(Server(httpx.Response(500, json={})).provider(), online)
    with pytest.raises(ProviderError):
        decide(p, b"screen")
    assert online.prompts == []
    assert asyncio.run(p.transcribe(b"audio", "audio/mp4")).text == "hello"
    assert p.can_listen
    alone = OwnAiFirst(Server(answer(DONE)).provider(), None)
    assert not alone.can_listen
    with pytest.raises(ProviderError, match="cannot listen"):
        asyncio.run(alone.transcribe(b"audio", "audio/mp4"))


def test_choosing_and_removing_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("jarvis_desktop.security.secrets.get_api_keys", dict)
    c = Controller(Settings(data_dir=tmp_path))
    assert not c.has_ai()
    assert c.set_local_ai(("http://example.com/v1", "m")) is not None
    assert c.set_local_ai((URL, "gemma3:12b")) is None
    assert c.has_ai() and build_provider(c.settings, {}).name == "local"
    env = {"JARVIS_DATA_DIR": str(tmp_path)}
    assert Settings.from_env(env).local_ai == (URL, "gemma3:12b")
    assert c.set_local_ai(None) is None
    assert Settings.from_env(env).local_ai is None and build_provider(c.settings, {}) is None


def test_a_passing_problem_does_not_make_it_blind_for_ever() -> None:
    down = httpx.Response(503, json={"error": "loading model"})
    server = Server(down, down, down, answer(DONE))
    p = server.provider()
    with pytest.raises(ProviderError, match="503"):
        decide(p, b"screen")
    assert decide(p, b"screen").status == "done"
    assert server.pictures()[-1] == 1 and "response_format" in server.bodies[-1]


def test_step_text_in_the_users_language_is_kept() -> None:
    action = {"tool": "read_window", "args_json": None, "description": "Read", "say": "পড়ছি"}
    text = json.dumps({"status": "continue", "summary": "", "action": action})
    got = decide(Server(answer(text)).provider()).action
    assert (got.say, got.args) == ("পড়ছি", {})


class _Web(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"data": [{"id": "gemma3:12b"}]}')

    def log_message(self, *_: Any) -> None:
        pass


def test_a_proxy_is_never_between_jarvis_and_this_pc(tmp_path, monkeypatch) -> None:
    """Offices set one for everything: nothing would work, and it would see the token."""
    from jarvis_desktop.client import AgentClient
    from jarvis_desktop.gui import _port_owner

    for name in ("http_proxy", "HTTP_PROXY"):
        monkeypatch.setenv(name, "http://127.0.0.1:9")
    for name in ("no_proxy", "NO_PROXY"):
        monkeypatch.delenv(name, raising=False)
    server = HTTPServer(("127.0.0.1", 0), _Web)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        port = server.server_port
        settings = Settings(data_dir=tmp_path, port=port)
        assert AgentClient(settings, "t").status()[0] == 200
        assert _port_owner(settings) == "other"  # it answered, and it is not JARVIS
        own = LocalProvider(f"http://127.0.0.1:{port}/v1", "gemma3:12b")
        assert asyncio.run(own.check())["gemma3:12b"]["ok"]
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.parametrize("data", [5, True, 1.5, "text", {"id": "x"}, [None, 3]])
def test_another_program_on_the_port_of_an_ai(data: Any) -> None:
    assert chat_models({"data": data}) == []


@pytest.mark.parametrize("choice", [("http://127.0.0.1:1234/v1", "other"), None])
def test_a_choice_is_saved_whole_or_not_at_all(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, choice: tuple[str, str] | None
) -> None:
    """An address without its model would keep JARVIS from starting again."""
    monkeypatch.setattr("jarvis_desktop.security.secrets.get_api_keys", dict)
    c = Controller(Settings(data_dir=tmp_path))
    assert c.set_local_ai((URL, "gemma3:12b")) is None
    real, times = os.fsync, iter([True])

    def filling_up(file: int) -> None:
        if next(times, None) is None:
            raise OSError(28, "No space left on device")
        real(file)

    monkeypatch.setattr(os, "fsync", filling_up)
    problem = c.set_local_ai(choice)
    saved = Settings.from_env({"JARVIS_DATA_DIR": str(tmp_path)}).local_ai
    assert saved == ((URL, "gemma3:12b") if problem else choice)
