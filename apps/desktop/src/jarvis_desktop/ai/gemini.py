"""Gemini adapter using the official google-genai SDK.

Uses ``client.aio.models.generate_content`` with a JSON response schema. The
SDK README calls this API "legacy but fully supported"; it is the most widely
documented path. Model ids are configuration, checked at startup.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from typing import Any

from pydantic import ValidationError

from jarvis_desktop import proxy
from jarvis_desktop.ai.models import (
    DECISION_RESPONSE_SCHEMA,
    TRANSCRIPT_RESPONSE_SCHEMA,
    AgentDecision,
    Transcript,
)
from jarvis_desktop.ai.openrouter import extract_json, parse_decision
from jarvis_desktop.ai.prompts import (
    SYSTEM_INSTRUCTION,
    TRANSCRIBE_INSTRUCTION,
    transcribe_request,
)
from jarvis_desktop.ai.provider import ProviderError

log = logging.getLogger(__name__)

# One slow or overloaded model must not hold a task for minutes: give each call a
# short timeout, then move on to the next model in the chain.
ATTEMPT_TIMEOUT_S = 25.0
# First try while another model is still waiting its turn: a healthy Flash model
# answers well within this, an overloaded one often hangs.
QUICK_TIMEOUT_S = 12.0
MAX_ROUNDS = 3  # times through the whole chain, within the budget below
ROUND_DELAY_S = 2.0
DECIDE_BUDGET_S = 90.0
# The phone gives up on a transcription after 60 s; answer well before that.
TRANSCRIBE_BUDGET_S = 45.0
# After a failure, prefer the other models for a while instead of waiting for
# the same overloaded one again on every step.
COOLDOWN_S = 300.0
# Thinking levels to try, lowest first; None = the model's own default.
_THINKING_FALLBACK: dict[str, str | None] = {"MINIMAL": "LOW", "LOW": None}


class _ModelMissingError(ProviderError):
    pass


class GeminiProvider:
    name = "gemini"

    def __init__(
        self,
        api_key: str,
        text_model: str,
        transcribe_model: str,
        fallback_models: tuple[str, ...] = (),
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        from google import genai

        # The key is held only by the SDK client in memory; never logged.
        without: Any = {"trust_env": False}
        self._client = genai.Client(
            api_key=api_key,
            http_options=None
            if proxy.usable()
            else genai.types.HttpOptions(client_args=without, async_client_args=without),
        )
        self.text_model = text_model
        self.transcribe_model = transcribe_model
        self.fallback_models = fallback_models
        self._clock = clock
        self._cooldown: dict[str, float] = {}  # model -> skip-if-possible until
        self._rejected_thinking: set[tuple[str, str]] = set()
        self.decide_budget_s = DECIDE_BUDGET_S
        self.transcribe_budget_s = TRANSCRIBE_BUDGET_S

    async def check_key(self) -> None:
        """Raise ProviderError if Google refuses the key (no tokens spent)."""
        from google.genai import errors

        try:
            await asyncio.wait_for(self._client.aio.models.get(model=self.text_model), 15)
        except errors.APIError as e:
            detail = str(getattr(e, "message", None) or "").lower()
            if e.code in (401, 403) or (e.code == 400 and "api key" in detail):
                raise ProviderError("Gemini rejected the API key", unavailable=True) from None
            raise ProviderError(f"Gemini API error {e.code}", retryable=True) from None
        except Exception as e:  # offline, DNS, timeout, ...
            raise ProviderError(
                f"could not reach Gemini ({type(e).__name__})", retryable=True
            ) from None

    async def check(self) -> dict[str, Any]:
        """Verify the configured models exist for this key (no tokens spent)."""
        out: dict[str, Any] = {}
        for model in dict.fromkeys((self.text_model, self.transcribe_model, *self.fallback_models)):
            try:
                info = await self._client.aio.models.get(model=model)
                out[model] = {"ok": True, "display_name": getattr(info, "display_name", None)}
            except Exception as e:  # report, do not crash startup
                out[model] = {"ok": False, "error": type(e).__name__}
        return out

    def _chain(self, primary: str) -> list[str]:
        """Models to try, in order: ones that failed recently go last."""
        now = self._clock()
        models = list(dict.fromkeys((primary, *self.fallback_models)))
        return sorted(models, key=lambda m: self._cooldown.get(m, 0.0) > now)

    def _thinking_for(self, model: str, wanted: str | None) -> str | None:
        while wanted is not None and (model, wanted) in self._rejected_thinking:
            wanted = _THINKING_FALLBACK.get(wanted)
        return wanted

    async def _generate(
        self,
        model: str,
        contents: list[Any],
        schema: dict[str, Any],
        system: str,
        thinking_level: str | None = None,
        budget_s: float = DECIDE_BUDGET_S,
    ) -> str:
        """Ask ``model``; if it is overloaded, slow or rate limited, ask the
        fallback models. Gives up with the last error when the budget is spent."""
        deadline = self._clock() + budget_s
        chain = self._chain(model)
        last = ProviderError("Gemini request timed out", retryable=True)
        for round_no in range(MAX_ROUNDS):
            if round_no:
                await asyncio.sleep(ROUND_DELAY_S * round_no)
            for candidate in list(chain):
                remaining = deadline - self._clock()
                if remaining < 1:
                    raise last
                quick = round_no == 0 and candidate != chain[-1]
                limit = QUICK_TIMEOUT_S if quick else ATTEMPT_TIMEOUT_S
                try:
                    text = await self._call(
                        candidate,
                        contents,
                        schema,
                        system,
                        thinking_level,
                        min(limit, remaining),
                    )
                except _ModelMissingError as e:
                    if candidate == model:
                        raise
                    chain.remove(candidate)  # a fallback this key cannot use
                    log.warning(str(e))
                    continue
                except ProviderError as e:
                    if not e.retryable:
                        raise
                    last = e
                    self._cooldown[candidate] = self._clock() + COOLDOWN_S
                    log.warning(
                        "gemini call failed",
                        extra={
                            "fields": {
                                "model": candidate,
                                "round": round_no + 1,
                                "error": str(e),
                            }
                        },
                    )
                    continue
                self._cooldown.pop(candidate, None)
                if candidate != model:
                    log.info("gemini fallback model used", extra={"fields": {"model": candidate}})
                return text
        raise last

    async def _call(
        self,
        model: str,
        contents: list[Any],
        schema: dict[str, Any],
        system: str,
        thinking_level: str | None,
        timeout_s: float,
    ) -> str:
        """One request to one model. Every failure becomes a ProviderError."""
        from google.genai import errors, types

        while True:
            level = self._thinking_for(model, thinking_level)
            config = types.GenerateContentConfig(
                system_instruction=system,
                response_mime_type="application/json",
                response_json_schema=schema,
                temperature=0.1,
                # Long "thinking" made every step slow; one desktop action at a
                # time needs little of it.
                thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel(level))
                if level
                else None,
            )
            try:
                resp = await asyncio.wait_for(
                    self._client.aio.models.generate_content(
                        model=model, contents=contents, config=config
                    ),
                    timeout=timeout_s,
                )
            except errors.APIError as e:
                code = getattr(e, "code", None)
                detail = str(getattr(e, "message", None) or "")
                # Google answers 400, not 401, for a mistyped key.
                if code in (401, 403) or (code == 400 and "api key" in detail.lower()):
                    raise ProviderError("Gemini rejected the API key", unavailable=True) from None
                if code == 404:
                    raise _ModelMissingError(
                        f"model {model!r} not found", unavailable=True
                    ) from None
                if code == 400 and level:
                    # Not every model accepts every level (e.g. no MINIMAL on
                    # gemini-3.8-flash). Remember it for this model only.
                    log.warning(
                        "gemini thinking level rejected",
                        extra={"fields": {"model": model, "level": level}},
                    )
                    self._rejected_thinking.add((model, level))
                    continue
                if code == 429:
                    raise ProviderError(
                        "Gemini rate limit reached (free tier?)", retryable=True
                    ) from None
                if code in (500, 502, 503, 504):
                    raise ProviderError(
                        f"Gemini is overloaded right now (error {code}). Try again in a minute.",
                        retryable=True,
                    ) from None
                raise ProviderError(f"Gemini API error {code}") from None
            except TimeoutError:
                raise ProviderError("Gemini request timed out", retryable=True) from None
            except Exception as e:  # connection refused, DNS, TLS, ...
                log.warning(
                    "gemini connection problem", extra={"fields": {"error": type(e).__name__}}
                )
                raise ProviderError(
                    "could not reach Gemini; check the PC's internet connection", retryable=True
                ) from None
            text = resp.text or ""
            if not text:
                raise ProviderError("model returned no content", retryable=True)
            return text

    async def decide(
        self, prompt: str, screenshot_jpeg: bytes | None, closeup_jpeg: bytes | None = None
    ) -> AgentDecision:
        from google.genai import types

        contents: list[Any] = [prompt]
        for picture in filter(None, (screenshot_jpeg, closeup_jpeg)):
            contents.append(types.Part.from_bytes(data=picture, mime_type="image/jpeg"))
        # One malformed answer should not end the whole task: ask once more.
        for _ in range(2):
            raw = await self._generate(
                self.text_model,
                contents,
                DECISION_RESPONSE_SCHEMA,
                SYSTEM_INSTRUCTION,
                "LOW",
                self.decide_budget_s,
            )
            decision = parse_decision(raw)
            if decision is not None:
                return decision
            log.warning("gemini returned an invalid decision")
        raise ProviderError("model returned an invalid decision")

    async def ask(self, system: str, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        raw = await self._generate(
            self.text_model, [prompt], schema, system, "LOW", self.decide_budget_s
        )
        answer = extract_json(raw)
        if answer is None:
            raise ProviderError("model returned an invalid answer")
        return answer

    async def transcribe(
        self, audio: bytes, mime_type: str, language: str | None = None
    ) -> Transcript:
        from google.genai import types

        contents: list[Any] = [
            types.Part.from_bytes(data=audio, mime_type=mime_type),
            transcribe_request(language),
        ]
        raw = await self._generate(
            self.transcribe_model,
            contents,
            TRANSCRIPT_RESPONSE_SCHEMA,
            TRANSCRIBE_INSTRUCTION,
            "MINIMAL",
            self.transcribe_budget_s,
        )
        try:
            result = Transcript.model_validate_json(raw)
            # Models invent plausible commands for silent audio; never run those.
            return result if result.has_speech else result.model_copy(update={"text": ""})
        except ValidationError:
            raise ProviderError("model returned an invalid transcript") from None
