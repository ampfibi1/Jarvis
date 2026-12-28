"""OpenRouter adapter that uses only the models OpenRouter offers for free.

The free models change often, so the list is read from OpenRouter itself and
sorted here; nothing has to be configured. A model that costs money is never
asked, so a key with credit on it cannot be charged by JARVIS.

OpenCode's free models are not supported on purpose: its documentation allows
them only inside OpenCode (https://opencode.ai/docs/zen/, checked 2026-12-24).
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from pydantic import ValidationError

from jarvis_desktop import proxy
from jarvis_desktop.ai.models import (
    DECISION_RESPONSE_SCHEMA,
    TRANSCRIPT_RESPONSE_SCHEMA,
    AgentDecision,
    Transcript,
)
from jarvis_desktop.ai.prompts import (
    SYSTEM_INSTRUCTION,
    TRANSCRIBE_INSTRUCTION,
    transcribe_request,
)
from jarvis_desktop.ai.provider import ProviderError

log = logging.getLogger(__name__)

BASE_URL = "https://openrouter.ai/api/v1"
FREE_ROUTER = "openrouter/free"  # OpenRouter's own "any free model" address
PRIVACY_URL = "openrouter.ai/settings/privacy"
MODELS_MAX_AGE_S = 6 * 3600.0
ATTEMPT_TIMEOUT_S = 40.0  # free models are slower than paid ones
QUICK_TIMEOUT_S = 25.0  # while another model is still waiting its turn
DECIDE_BUDGET_S = 100.0
TRANSCRIBE_BUDGET_S = 45.0  # the phone gives up after 60 s
COOLDOWN_S = 300.0
MAX_MODELS = 4  # failed requests may count towards the daily limit too
MAX_OUTPUT_TOKENS = 4000

# Tried first when they are on offer. All others are sorted by what they can do.
PREFERRED = (
    "google/gemma-4-31b-it:free",
    "nvidia/nemotron-3.5-super-vl:free",
    "particle-ai/particle-1:free",
    "google/gemma-4-26b-a4b-it:free",
    "z-ai/glm-5.3:free",
)
# Too small or too specialised to plan desktop steps.
UNSUITABLE = ("liquid/", "scaledown/")

AUDIO_FORMATS = {
    "audio/mp4": "m4a",
    "audio/m4a": "m4a",
    "audio/x-m4a": "m4a",
    "audio/aac": "aac",
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/webm": "webm",
    "audio/ogg": "ogg",
    "audio/mpeg": "mp3",
}
NO_PICTURE = (
    "\n\n(You cannot see a picture of the screen. Work only from ui_elements and the "
    "other text above, and do not use mouse_click.)"
)


class _NextModelError(ProviderError):
    """This model did not work; another one may."""

    def __init__(self, message: str, *, privacy: bool = False) -> None:
        super().__init__(message, retryable=True)
        self.privacy = privacy


@dataclass(frozen=True)
class FreeModel:
    id: str
    image: bool = False
    audio: bool = False
    parameters: frozenset[str] = frozenset()


def is_free_id(model_id: str) -> bool:
    return model_id.endswith(":free") or model_id == FREE_ROUTER


def _zero(price: Any) -> bool:
    try:
        return float(price or 0) == 0
    except (TypeError, ValueError):
        return False


def free_models(data: Any) -> list[FreeModel]:
    """The usable free models in an answer of ``GET /models``, best first."""
    found = []
    for m in data if isinstance(data, list) else []:
        if not isinstance(m, dict):
            continue
        model_id = m.get("id")
        # "~vendor/model-latest" only points to another entry of the same list.
        if not isinstance(model_id, str) or model_id.startswith(("~", *UNSUITABLE)):
            continue
        pricing = m.get("pricing")
        if not model_id.endswith(":free") or not isinstance(pricing, dict):
            continue
        if not all(_zero(p) for p in pricing.values()):
            continue
        shape = m.get("architecture") or {}
        inputs = shape.get("input_modalities") or []
        if "text" not in inputs or shape.get("output_modalities") != ["text"]:
            continue
        found.append(
            FreeModel(
                model_id,
                image="image" in inputs,
                audio="audio" in inputs,
                parameters=frozenset(m.get("supported_parameters") or ()),
            )
        )
    return sorted(found, key=_rank)


def _rank(m: FreeModel) -> tuple[int, bool, bool, str]:
    place = PREFERRED.index(m.id) if m.id in PREFERRED else len(PREFERRED)
    return place, not m.image, "structured_outputs" not in m.parameters, m.id


def picture_part(jpeg: bytes) -> dict[str, Any]:
    url = "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()
    return {"type": "image_url", "image_url": {"url": url}}


def extract_json(text: str) -> dict[str, Any] | None:
    """The first JSON object in an answer that may have text or ``` around it."""
    decoder = json.JSONDecoder()
    text = text.rsplit("</think>", 1)[-1]
    start = text.find("{")
    while start != -1:
        try:
            value, _ = decoder.raw_decode(text, start)
        except (ValueError, RecursionError):
            start = text.find("{", start + 1)
            continue
        return value if isinstance(value, dict) else None
    return None


def parse_decision(text: str) -> AgentDecision | None:
    """Read a decision, forgiving only differences in form. The arguments are
    still validated by the tool's own model before anything runs."""
    raw = extract_json(text)
    if raw is None:
        return None
    raw = {k: v for k, v in raw.items() if v is not None}
    action = raw.get("action")
    if isinstance(action, dict):
        if not action.get("tool"):
            raw.pop("action")
        else:
            args = action.get("args_json") or action.get("args") or {}
            say = action.get("say")
            raw["action"] = {
                "tool": action["tool"],
                "args_json": args if isinstance(args, str) else json.dumps(args),
                "description": action.get("description") or raw.get("summary") or "Next step",
                "say": say if isinstance(say, str) else "",
            }
    elif "action" in raw:
        raw.pop("action")
    try:
        return AgentDecision.model_validate(raw)
    except ValidationError:
        return None


def _next_midnight(now: datetime) -> datetime:
    return (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)


class OpenRouterProvider:
    name = "openrouter"

    def __init__(
        self,
        api_key: str,
        models: tuple[str, ...] = (),
        transport: httpx.AsyncBaseTransport | None = None,
        clock: Callable[[], float] = time.monotonic,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        if not all(is_free_id(m) for m in models):
            raise ValueError("only free OpenRouter models can be used")
        self._key = api_key
        self._wanted = models
        self._transport = transport
        self._clock = clock
        self._now = now
        self._models: list[FreeModel] = []
        self._models_at: float | None = None
        self._cooldown: dict[str, float] = {}
        self._used_up_until: datetime | None = None
        self.decide_budget_s = DECIDE_BUDGET_S
        self.transcribe_budget_s = TRANSCRIBE_BUDGET_S
        self.alone = True  # no other AI service to suggest or fall back to

    async def _request(
        self, method: str, path: str, timeout_s: float, body: dict[str, Any] | None = None
    ) -> tuple[int, Any]:
        try:
            async with httpx.AsyncClient(
                transport=self._transport, timeout=timeout_s, trust_env=proxy.usable()
            ) as client:
                r = await asyncio.wait_for(
                    client.request(
                        method,
                        BASE_URL + path,
                        json=body,
                        headers={"Authorization": f"Bearer {self._key}"},
                    ),
                    timeout=timeout_s,
                )
        except (TimeoutError, httpx.TimeoutException):
            raise _NextModelError("OpenRouter request timed out") from None
        except httpx.HTTPError as e:
            log.warning(
                "openrouter connection problem", extra={"fields": {"error": type(e).__name__}}
            )
            raise ProviderError(
                "could not reach OpenRouter; check the PC's internet connection", retryable=True
            ) from None
        try:
            return r.status_code, r.json()
        except ValueError:
            return r.status_code, None

    async def _available(self) -> list[FreeModel]:
        fresh = self._models_at is not None and (self._clock() - self._models_at < MODELS_MAX_AGE_S)
        if not fresh:
            try:
                status, body = await self._request("GET", "/models", 20)
            except ProviderError:
                if not self._models:
                    raise
                status, body = 0, None
            found = free_models(body.get("data")) if isinstance(body, dict) else []
            if status == 200 and found:
                self._models, self._models_at = found, self._clock()
        if not self._wanted:
            return self._models
        known = {m.id: m for m in self._models}
        return [known.get(m, FreeModel(m)) for m in self._wanted]

    def _order(self, models: list[FreeModel]) -> list[FreeModel]:
        """Models that failed a moment ago go last."""
        now = self._clock()
        return sorted(models, key=lambda m: self._cooldown.get(m.id, 0.0) > now)[:MAX_MODELS]

    async def check(self) -> dict[str, Any]:
        """Verify the key and list the models JARVIS would use (costs nothing)."""
        out: dict[str, Any] = {}
        try:
            await self.check_key()
            models = await self._available()
        except ProviderError as e:
            return {"openrouter": {"ok": False, "error": str(e)}}
        for m in self._order(models):
            out[m.id] = {"ok": True, "sees_screen": m.image, "hears_voice": m.audio}
        return out or {"openrouter": {"ok": False, "error": "no free models right now"}}

    async def check_key(self) -> None:
        status, body = await self._request("GET", "/key", 15)
        if status != 200:
            raise self._error(status, body)

    def _error(self, status: int, body: Any) -> ProviderError:
        error = body.get("error") if isinstance(body, dict) else None
        message = str(error.get("message") or "").lower() if isinstance(error, dict) else ""
        if status == 401:
            return ProviderError("OpenRouter rejected the API key", unavailable=True)
        if status == 402:
            return ProviderError(
                "OpenRouter says this account has a negative balance; "
                "free models work again once it is settled",
                unavailable=True,
            )
        if status == 429 and "per-day" in message:
            self._used_up_until = _next_midnight(self._now())
            return self._used_up()
        if status == 429 and "per-min" in message:
            return ProviderError(
                "OpenRouter's free limit is 20 requests a minute. Try again in a minute.",
                retryable=True,
            )
        if status == 404 and ("data policy" in message or "privacy" in message):
            return _NextModelError(
                "Your OpenRouter privacy settings block its free models. "
                f"Allow free models at {PRIVACY_URL}, then try again.",
                privacy=True,
            )
        if status == 429:
            return _NextModelError("OpenRouter's free models are busy. Try again in a minute.")
        return _NextModelError(f"OpenRouter error {status}")

    def _used_up(self) -> ProviderError:
        hint = " A free Gemini key, added in the JARVIS window, gives you more."
        return ProviderError(
            "Today's free OpenRouter requests are used up. "
            "They start again at midnight UTC." + (hint if self.alone else "")
        )

    async def _ask(
        self,
        model: FreeModel,
        content: list[dict[str, Any]],
        schema: dict[str, Any],
        system: str,
        timeout_s: float,
    ) -> str:
        body: dict[str, Any] = {
            "model": model.id,
            "messages": [
                {
                    "role": "system",
                    # Not every free model enforces a schema, so all are told it.
                    "content": f"{system}\n\nAnswer with one JSON object and nothing else. "
                    f"It must match this JSON Schema:\n{json.dumps(schema)}",
                },
                {"role": "user", "content": content},
            ],
            "temperature": 0.1,
            "max_tokens": MAX_OUTPUT_TOKENS,
        }
        if "structured_outputs" in model.parameters:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "answer", "schema": schema},
            }
        elif "response_format" in model.parameters:
            body["response_format"] = {"type": "json_object"}
        if "reasoning" in model.parameters:
            body["reasoning"] = {"effort": "low", "exclude": True}
        status, answer = await self._request("POST", "/chat/completions", timeout_s, body)
        if status != 200:
            raise self._error(status, answer)
        try:
            # A failure during generation arrives with status 200.
            choice = (answer.get("choices") or [{}])[0]
            error = answer.get("error") or choice.get("error")
            text = (choice.get("message") or {}).get("content")
        except (AttributeError, LookupError, TypeError):
            raise _NextModelError("OpenRouter sent an unreadable answer") from None
        if error:
            code = error.get("code") if isinstance(error, dict) else None
            raise self._error(code if isinstance(code, int) else 502, {"error": error})
        if not isinstance(text, str) or not text.strip():
            raise _NextModelError("model returned no content")
        return text

    async def _first_good[T](
        self,
        models: list[FreeModel],
        ask: Callable[[FreeModel, float], Any],
        read: Callable[[str], T | None],
        budget_s: float,
    ) -> T:
        """The first usable answer, asking one model after the other."""
        if self._used_up_until is not None:
            if self._now() < self._used_up_until:
                raise self._used_up()
            self._used_up_until = None
        deadline = self._clock() + budget_s
        chain = self._order(models)
        last: ProviderError = ProviderError("OpenRouter has no free model for this right now")
        for i, model in enumerate(chain):
            remaining = deadline - self._clock()
            if remaining < 1:
                break
            limit = ATTEMPT_TIMEOUT_S if i == len(chain) - 1 else QUICK_TIMEOUT_S
            try:
                result = read(await ask(model, min(limit, remaining)))
                if result is None:
                    raise _NextModelError("model returned an invalid answer")
            except _NextModelError as e:
                # What the user can fix matters more than "busy".
                if not (isinstance(last, _NextModelError) and last.privacy):
                    last = e
                self._cooldown[model.id] = self._clock() + COOLDOWN_S
                log.warning(
                    "openrouter call failed",
                    extra={"fields": {"model": model.id, "error": str(e)}},
                )
                continue
            self._cooldown.pop(model.id, None)
            return result
        raise last

    async def decide(
        self, prompt: str, screenshot_jpeg: bytes | None, closeup_jpeg: bytes | None = None
    ) -> AgentDecision:
        pictures = [picture_part(p) for p in (screenshot_jpeg, closeup_jpeg) if p]

        async def ask(model: FreeModel, timeout_s: float) -> str:
            blind = bool(pictures) and not model.image
            content: list[dict[str, Any]] = [
                {"type": "text", "text": prompt + (NO_PICTURE if blind else "")}
            ]
            if model.image:
                content += pictures
            return await self._ask(
                model, content, DECISION_RESPONSE_SCHEMA, SYSTEM_INSTRUCTION, timeout_s
            )

        return await self._first_good(
            await self._available(), ask, parse_decision, self.decide_budget_s
        )

    async def ask(self, system: str, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        async def one(model: FreeModel, timeout_s: float) -> str:
            content = [{"type": "text", "text": prompt}]
            return await self._ask(model, content, schema, system, timeout_s)

        return await self._first_good(
            await self._available(), one, extract_json, self.decide_budget_s
        )

    async def transcribe(
        self, audio: bytes, mime_type: str, language: str | None = None
    ) -> Transcript:
        models = [m for m in await self._available() if m.audio]
        if not models:
            raise ProviderError(
                "OpenRouter has no free model that understands voice right now. Type instead, "
                "or add a free Gemini key in the JARVIS window."
            )
        content: list[dict[str, Any]] = [
            {"type": "text", "text": transcribe_request(language)},
            {
                "type": "input_audio",
                "input_audio": {
                    "data": base64.b64encode(audio).decode(),
                    "format": AUDIO_FORMATS.get(mime_type, "m4a"),
                },
            },
        ]

        async def ask(model: FreeModel, timeout_s: float) -> str:
            return await self._ask(
                model, content, TRANSCRIPT_RESPONSE_SCHEMA, TRANSCRIBE_INSTRUCTION, timeout_s
            )

        def read(text: str) -> Transcript | None:
            try:
                return Transcript.model_validate(extract_json(text))
            except ValidationError:
                return None

        result = await self._first_good(models, ask, read, self.transcribe_budget_s)
        # Models invent plausible commands for silent audio; never run those.
        return result if result.has_speech else result.model_copy(update={"text": ""})
