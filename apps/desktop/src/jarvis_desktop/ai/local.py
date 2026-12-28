"""An AI that runs on the user's own computer: Ollama, LM Studio, llama.cpp, ...

They all speak the same dialect (``/v1/models`` and ``/v1/chat/completions``).
Nothing leaves the computer then: when this is set up, pictures and texts from
the screen go to it alone and never to an online service (see OwnAiFirst).
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Callable
from typing import Any

import httpx

from jarvis_desktop import proxy
from jarvis_desktop.ai.models import DECISION_RESPONSE_SCHEMA, AgentDecision, Transcript
from jarvis_desktop.ai.openrouter import NO_PICTURE, extract_json, parse_decision, picture_part
from jarvis_desktop.ai.prompts import SYSTEM_INSTRUCTION
from jarvis_desktop.ai.provider import AgentProvider, ProviderError

log = logging.getLogger(__name__)

# Where these programs answer when nobody changed their settings.
KNOWN_SERVERS = {
    "Ollama": "http://127.0.0.1:11434/v1",
    "LM Studio": "http://127.0.0.1:1234/v1",
    "llama.cpp": "http://127.0.0.1:8080/v1",
    "Jan": "http://127.0.0.1:1337/v1",
}
ANSWER_TIMEOUT_S = 180.0  # the first answer also loads the model
MAX_OUTPUT_TOKENS = 2000
# Models of these kinds do not hold a conversation.
_NOT_CHAT = ("embed", "rerank", "whisper", "tts", "bge-", "clip")
# Known to see pictures; only used to suggest a good one first.
_SEES = ("vl", "vision", "gemma3", "gemma-3", "gemma4", "gemma-4", "llava", "minicpm-v", "pixtral")


def chat_models(body: Any) -> list[str]:
    """The model ids in an answer of ``GET /models``, those that see pictures first."""
    data = body.get("data") if isinstance(body, dict) else None
    listed = data if isinstance(data, list) else []  # any program may be on this port
    ids = [m.get("id") for m in listed if isinstance(m, dict)]
    names = [i for i in ids if isinstance(i, str) and not any(w in i.lower() for w in _NOT_CHAT)]
    return sorted(names, key=lambda n: not any(w in n.lower() for w in _SEES))


async def find_servers(
    transport: httpx.AsyncBaseTransport | None = None,
) -> list[tuple[str, str, list[str]]]:
    """(program, address, models) of every AI server that answers on this computer."""

    async def ask(name: str, url: str) -> tuple[str, str, list[str]] | None:
        try:
            async with httpx.AsyncClient(transport=transport, timeout=3, trust_env=False) as client:
                r = await client.get(url + "/models")
                models = chat_models(r.json()) if r.status_code == 200 else []
        except (httpx.HTTPError, ValueError):
            return None
        return (name, url, models) if models else None

    found = await asyncio.gather(*(ask(n, u) for n, u in KNOWN_SERVERS.items()))
    return [f for f in found if f is not None]


class LocalProvider:
    name = "local"

    def __init__(
        self, url: str, model: str, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self.url = url.rstrip("/")
        self.model = model
        self._transport = transport
        self._pictures = True  # until the model refuses one
        self._schema = True  # until the server refuses it

    async def _request(
        self, method: str, path: str, timeout_s: float, body: dict[str, Any] | None = None
    ) -> tuple[int, Any]:
        try:
            # http:// is this computer or the network at home: no proxy leads there.
            async with httpx.AsyncClient(
                transport=self._transport,
                timeout=timeout_s,
                trust_env=self.url.startswith("https://") and proxy.usable(),
            ) as client:
                r = await client.request(method, self.url + path, json=body)
        except httpx.TimeoutException:
            raise ProviderError(
                f"the AI on your computer ({self.model}) took too long; a smaller model is faster",
                retryable=True,
            ) from None
        except httpx.HTTPError:
            raise ProviderError(
                f"no AI answers at {self.url}; start Ollama or LM Studio and try again",
                retryable=True,
            ) from None
        try:
            return r.status_code, r.json()
        except ValueError:
            return r.status_code, None

    async def check(self) -> dict[str, Any]:
        try:
            status, body = await self._request("GET", "/models", 10)
        except ProviderError as e:
            return {self.model: {"ok": False, "error": str(e)}}
        if status != 200 or self.model not in chat_models(body):
            return {self.model: {"ok": False, "error": f"{self.url} does not have this model"}}
        return {self.model: {"ok": True, "on_this_computer": True}}

    async def decide(
        self, prompt: str, screenshot_jpeg: bytes | None, closeup_jpeg: bytes | None = None
    ) -> AgentDecision:
        pictures = [picture_part(p) for p in (screenshot_jpeg, closeup_jpeg) if p]
        return await self._answer(
            prompt, pictures, SYSTEM_INSTRUCTION, DECISION_RESPONSE_SCHEMA, parse_decision
        )

    async def ask(self, system: str, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        return await self._answer(prompt, [], system, schema, extract_json)

    async def _answer[T](
        self,
        prompt: str,
        pictures: list[dict[str, Any]],
        system: str,
        asked: dict[str, Any],
        read: Callable[[str], T | None],
    ) -> T:
        status = 0
        invalid = False
        sees, schema = self._pictures, self._schema
        # Not every model sees and not every server knows schemas. Leave out what is
        # refused, and remember it if that helped: the server may just be starting.
        # An unreadable answer is asked for once more.
        for _ in range(4):
            seeing = bool(pictures) and sees
            text = prompt + (NO_PICTURE if pictures and not seeing else "")
            body: dict[str, Any] = {
                "model": self.model,
                "messages": [
                    {
                        "role": "system",
                        "content": f"{system}\n\nAnswer with one JSON object and "
                        "nothing else. It must match this JSON Schema:\n" + json.dumps(asked),
                    },
                    {
                        "role": "user",
                        "content": [{"type": "text", "text": text}, *(pictures if seeing else [])],
                    },
                ],
                "temperature": 0.1,
                "max_tokens": MAX_OUTPUT_TOKENS,
            }
            if schema:
                body["response_format"] = {
                    "type": "json_schema",
                    "json_schema": {"name": "answer", "schema": asked},
                }
            status, answer = await self._request(
                "POST", "/chat/completions", ANSWER_TIMEOUT_S, body
            )
            if status == 200:
                self._pictures, self._schema = sees, schema
                self._check_context(answer, len(text))
                found = read(content_of(answer))
                if found is not None:
                    return found
                if invalid:
                    break
                invalid = True
            elif status == 404:
                raise ProviderError(f"{self.url} does not have the model {self.model}")
            elif seeing and "image" in json.dumps(answer).lower():
                sees = False
            elif schema:
                schema = False
            elif seeing:
                sees = False
            else:
                break
        if invalid:
            raise ProviderError(
                f"{self.model} did not give a usable answer; a larger model may do better"
            )
        raise ProviderError(f"the AI on your computer answered with error {status}")

    def _check_context(self, answer: Any, chars: int) -> None:
        """Ollama silently cuts a prompt that is longer than its context setting."""
        usage = answer.get("usage") if isinstance(answer, dict) else None
        read = usage.get("prompt_tokens") if isinstance(usage, dict) else None
        if isinstance(read, int) and 0 < read < chars // 8:
            raise ProviderError(
                "the AI on your computer read only part of the question. Give it a larger "
                "context: 16384 or more (in Ollama: Settings, Context length)"
            )

    async def transcribe(
        self, audio: bytes, mime_type: str, language: str | None = None
    ) -> Transcript:
        raise ProviderError(
            "The AI on your computer cannot listen. Type instead, or add a free Gemini key "
            "in the JARVIS window; it is then used for your voice only."
        )


def content_of(answer: Any) -> str:
    try:
        text = answer["choices"][0]["message"]["content"]
    except (KeyError, LookupError, TypeError):
        return ""
    return text if isinstance(text, str) else ""


class OwnAiFirst:
    """The screen goes to the user's own AI only; an online one just hears the voice."""

    def __init__(self, own: LocalProvider, online: AgentProvider | None) -> None:
        self.own = own
        self.online = online
        self.name = own.name + (f"+{online.name} (voice)" if online else "")
        self.can_listen = online is not None and getattr(online, "can_listen", True)
        self.decide: Callable[..., Any] = own.decide
        self.ask: Callable[..., Any] = own.ask
        listener = online if online is not None and self.can_listen else own
        self.transcribe: Callable[..., Any] = listener.transcribe

    async def check(self) -> dict[str, Any]:
        out = await self.own.check()
        if self.online is not None:
            out.update(await self.online.check())
        return out
