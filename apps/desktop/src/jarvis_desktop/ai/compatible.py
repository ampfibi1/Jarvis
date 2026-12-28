"""Paid services that speak OpenAI's dialect: OpenAI itself, Grok, and any other one.

Which fields a model accepts differs from service to service. What is refused is left out
the next time, so a new model works without a new version of JARVIS.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx

from jarvis_desktop import proxy
from jarvis_desktop.ai.local import chat_models, content_of
from jarvis_desktop.ai.models import DECISION_RESPONSE_SCHEMA, AgentDecision, Transcript, strict
from jarvis_desktop.ai.openrouter import (
    AUDIO_FORMATS,
    NO_PICTURE,
    extract_json,
    parse_decision,
    picture_part,
)
from jarvis_desktop.ai.prompts import SYSTEM_INSTRUCTION
from jarvis_desktop.ai.provider import ProviderError, no_credit

log = logging.getLogger(__name__)

ANSWER_TIMEOUT_S = 60.0
DECIDE_BUDGET_S = 100.0
TRANSCRIBE_BUDGET_S = 45.0  # the phone gives up after 60 s
MAX_OUTPUT_TOKENS = 16000  # thinking counts, too
MAX_KEY_ERROR = 4000


@dataclass(frozen=True)
class Service:
    name: str
    title: str  # shown to people
    url: str
    listens: str = ""  # path of its speech recognition
    hears_with: str = ""  # the model for that, if one has to be named
    billing: str = ""
    about_key: str = ""  # asked first where everybody may read the list of models


OPENAI_API = Service(
    "openai",
    "OpenAI",
    "https://api.openai.com/v1",
    listens="/audio/transcriptions",
    hears_with="gpt-transcribe",
    billing="platform.openai.com/settings/organization/billing",
)
GROK_API = Service("grok", "Grok", "https://api.x.ai/v1", listens="/stt", billing="console.x.ai")


def other_service(url: str) -> Service:
    """A service JARVIS has no page for. People know it by its address."""
    host = urlsplit(url).hostname or "the AI service"
    return Service("other", host, url, about_key="/key" if host == "openrouter.ai" else "")


def _message(body: Any) -> str:
    """What the service says went wrong. For decisions only: it is not shown."""
    error = body.get("error", body) if isinstance(body, dict) else body
    return json.dumps(error)[:MAX_KEY_ERROR].lower() if error else ""


class CompatibleProvider:
    def __init__(
        self,
        service: Service,
        api_key: str,
        model: str,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.service = service
        self.name = service.name
        self.can_listen = bool(service.listens)
        self.model = model
        self._key = api_key
        self._transport = transport
        # Fields that not every model knows, in the order in which they are given up.
        self._extras: dict[str, Any] = {
            "reasoning_effort": "low",  # one desktop action at a time needs little thinking
            "response_format": {
                "type": "json_schema",
                # The schema itself is added to every question.
                "json_schema": {"name": "answer", "strict": True},
            },
        }
        self._limit = "max_completion_tokens"
        self._sees = True
        # Kinds of requests that were answered: with a picture or without. A later refusal
        # is then about what was in the request, not about what the model can do.
        self._worked: set[bool] = set()
        self.decide_budget_s = DECIDE_BUDGET_S
        self.transcribe_budget_s = TRANSCRIBE_BUDGET_S
        self.alone = True

    async def _request(
        self, method: str, path: str, timeout_s: float, **what: Any
    ) -> tuple[int, Any]:
        title = self.service.title
        try:
            async with httpx.AsyncClient(
                transport=self._transport, timeout=timeout_s, trust_env=proxy.usable()
            ) as client:
                r = await asyncio.wait_for(
                    client.request(
                        method,
                        self.service.url + path,
                        headers={"Authorization": f"Bearer {self._key}"},
                        **what,
                    ),
                    timeout=timeout_s,
                )
        except (TimeoutError, httpx.TimeoutException):
            raise ProviderError(f"{title} request timed out", retryable=True) from None
        except httpx.HTTPError as e:
            log.warning(
                "AI connection problem",
                extra={"fields": {"service": self.name, "error": type(e).__name__}},
            )
            raise ProviderError(
                f"could not reach {title}; check the PC's internet connection", retryable=True
            ) from None
        try:
            return r.status_code, r.json()
        except ValueError:
            return r.status_code, None

    def _error(self, status: int, body: Any) -> ProviderError:
        title, message = self.service.title, _message(body)
        # xAI answers 400 for a mistyped key.
        if status == 401 or (status in (400, 403) and "api key" in message):
            return ProviderError(f"{title} rejected the API key", unavailable=True)
        if no_credit(status, message):
            where = f" Add some at {self.service.billing}" if self.service.billing else ""
            return ProviderError(
                f"Your {title} account has no credit left.{where}", unavailable=True
            )
        if status == 404:
            return ProviderError(f"{title} has no model {self.model} for this key")
        if status == 429:
            return ProviderError(
                f"{title}'s limit for this key is reached. Try again in a minute.", retryable=True
            )
        return ProviderError(f"{title} API error {status}", retryable=status >= 500)

    async def models(self) -> list[str]:
        """The models this key can use. Costs nothing."""
        for path in (self.service.about_key, "/models"):
            if path:
                status, body = await self._request("GET", path, 15)
                if status != 200:
                    raise self._error(status, body)
        # Most services send {"data": [...]}, some only the list.
        return chat_models({"data": body} if isinstance(body, list) else body)

    async def check_key(self) -> None:
        await self.models()

    async def check(self) -> dict[str, Any]:
        try:
            found = await self.models()
        except ProviderError as e:
            return {self.model: {"ok": False, "error": str(e)}}
        if found and self.model not in found:
            return {self.model: {"ok": False, "error": "this key cannot use this model"}}
        return {self.model: {"ok": True, "hears_voice": self.can_listen}}

    def _give_up(self, message: str, pictures: bool) -> bool:
        """Leave out what the model did not accept. False if there is nothing left."""
        if self._limit in message and self._limit != "max_tokens":
            self._limit = "max_tokens"
        elif named := next((f for f in self._extras if f in message), None):
            del self._extras[named]
        elif pictures and self._sees and "image" in message:
            self._sees = False
        elif self._extras:
            self._extras.popitem()
        elif self._limit != "max_tokens":
            self._limit = "max_tokens"
        elif pictures and self._sees:
            self._sees = False
        else:
            return False
        return True

    async def decide(
        self, prompt: str, screenshot_jpeg: bytes | None, closeup_jpeg: bytes | None = None
    ) -> AgentDecision:
        pictures = [picture_part(p) for p in (screenshot_jpeg, closeup_jpeg) if p]
        decision = await self._answer(
            prompt, pictures, SYSTEM_INSTRUCTION, DECISION_RESPONSE_SCHEMA, parse_decision
        )
        if decision is None:
            raise ProviderError("model returned an invalid decision")
        return decision

    async def ask(self, system: str, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        answer = await self._answer(prompt, [], system, schema, extract_json)
        if answer is None:
            raise ProviderError("model returned an invalid answer")
        return answer

    async def _answer[T](
        self,
        prompt: str,
        pictures: list[dict[str, Any]],
        system: str,
        schema: dict[str, Any],
        read: Callable[[str], T | None],
    ) -> T | None:
        before = dict(self._extras), self._limit, self._sees
        deadline = asyncio.get_running_loop().time() + self.decide_budget_s
        invalid = 0
        while True:
            left = deadline - asyncio.get_running_loop().time()
            if left < 1:
                raise ProviderError(f"{self.service.title} request timed out", retryable=True)
            seeing = bool(pictures) and self._sees
            text = prompt + (NO_PICTURE if pictures and not seeing else "")
            body = {
                "model": self.model,
                "messages": [
                    {
                        "role": "system",
                        # Not every service enforces a schema, so all are told it.
                        "content": f"{system}\n\nAnswer with one JSON object and "
                        "nothing else. It must match this JSON Schema:\n" + json.dumps(schema),
                    },
                    {
                        "role": "user",
                        "content": [{"type": "text", "text": text}, *(pictures if seeing else [])],
                    },
                ],
                self._limit: MAX_OUTPUT_TOKENS,
                **self._extras,
            }
            if form := self._extras.get("response_format"):
                asked = {**form["json_schema"], "schema": strict(schema)}
                body["response_format"] = {**form, "json_schema": asked}
            status, answer = await self._request(
                "POST", "/chat/completions", min(ANSWER_TIMEOUT_S, left), json=body
            )
            if status == 200:
                found = read(content_of(answer))
                if found is not None:
                    if bool(pictures) in self._worked:
                        self._extras, self._limit, self._sees = before
                    self._worked.add(bool(pictures))
                    return found
                invalid += 1
                if invalid == 2:  # one malformed answer should not end the whole task
                    return None
                continue
            error = self._error(status, answer)
            if status not in (400, 422) or error.unavailable:
                raise error
            if not self._give_up(_message(answer), bool(pictures)):
                self._extras, self._limit, self._sees = before  # it was something else
                raise error

    async def transcribe(
        self, audio: bytes, mime_type: str, language: str | None = None
    ) -> Transcript:
        title = self.service.title
        if not self.service.listens:
            raise ProviderError(
                f"{title} cannot listen. Type instead, or add a free Gemini key in the JARVIS "
                "window; it then hears your voice."
            )
        fields = {}
        if self.service.hears_with:
            fields["model"] = self.service.hears_with
        elif language:
            fields["language"] = language.split("-")[0].lower()
        name = "speech." + AUDIO_FORMATS.get(mime_type, "m4a")
        status, answer = await self._request(
            "POST",
            self.service.listens,
            self.transcribe_budget_s,
            data=fields,  # httpx sends these before the file, as xAI wants it
            files={"file": (name, audio, mime_type)},
        )
        if status != 200:
            raise self._error(status, answer)
        text = answer.get("text") if isinstance(answer, dict) else None
        if not isinstance(text, str):
            raise ProviderError("model returned an invalid transcript")
        text = text.strip()
        return Transcript(has_speech=bool(text), text=text[:4000], language=_language(answer))


def _language(answer: dict[str, Any]) -> str:
    """OpenAI lists {"code": ...}, xAI names one."""
    found = answer.get("languages")
    if isinstance(found, list) and found and isinstance(found[0], dict):
        return str(found[0].get("code") or "mixed")
    return str(answer.get("language") or "mixed")
