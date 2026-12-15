"""Gemini adapter using the official google-genai SDK.

Uses ``client.aio.models.generate_content`` with a JSON response schema. The
SDK README calls this API "legacy but fully supported"; it is the most widely
documented path. Model ids are configuration, checked at startup.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from pydantic import ValidationError

from jarvis_desktop.ai.models import (
    DECISION_RESPONSE_SCHEMA,
    TRANSCRIPT_RESPONSE_SCHEMA,
    AgentDecision,
    Transcript,
)
from jarvis_desktop.ai.prompts import SYSTEM_INSTRUCTION, TRANSCRIBE_INSTRUCTION
from jarvis_desktop.ai.provider import ProviderError

log = logging.getLogger(__name__)

MAX_ATTEMPTS = 3
REQUEST_TIMEOUT_S = 60


class GeminiProvider:
    name = "gemini"

    def __init__(self, api_key: str, text_model: str, transcribe_model: str) -> None:
        from google import genai

        # The key is held only by the SDK client in memory; never logged.
        self._client = genai.Client(api_key=api_key)
        self.text_model = text_model
        self.transcribe_model = transcribe_model
        self._thinking_ok = True  # cleared if the model rejects a thinking level

    async def check(self) -> dict[str, Any]:
        """Verify the configured models exist for this key (no tokens spent)."""
        out: dict[str, Any] = {}
        for model in {self.text_model, self.transcribe_model}:
            try:
                info = await self._client.aio.models.get(model=model)
                out[model] = {"ok": True, "display_name": getattr(info, "display_name", None)}
            except Exception as e:  # report, do not crash startup
                out[model] = {"ok": False, "error": type(e).__name__}
        return out

    async def _generate(
        self,
        model: str,
        contents: list[Any],
        schema: dict[str, Any],
        system: str,
        thinking_level: str | None = None,
    ) -> str:
        from google.genai import errors, types

        def make_config(thinking: bool) -> Any:
            return types.GenerateContentConfig(
                system_instruction=system,
                response_mime_type="application/json",
                response_json_schema=schema,
                temperature=0.1,
                # Long "thinking" made every step slow; one desktop action at a
                # time needs little of it.
                thinking_config=types.ThinkingConfig(
                    thinking_level=types.ThinkingLevel(thinking_level)
                )
                if thinking and thinking_level
                else None,
            )

        config = make_config(self._thinking_ok)
        delay = 2.0
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                resp = await asyncio.wait_for(
                    self._client.aio.models.generate_content(
                        model=model, contents=contents, config=config
                    ),
                    timeout=REQUEST_TIMEOUT_S,
                )
                text = resp.text or ""
                if not text:
                    raise ProviderError("model returned no content")
                return text
            except errors.APIError as e:
                code = getattr(e, "code", None)
                retryable = code in (429, 500, 502, 503, 504)
                if code in (401, 403):
                    raise ProviderError("Gemini rejected the API key", unavailable=True) from None
                if code == 404:
                    raise ProviderError(f"model {model!r} not found", unavailable=True) from None
                if code == 400 and self._thinking_ok and thinking_level:
                    # This model does not accept a thinking level: retry without it.
                    log.warning("gemini thinking_level rejected; retrying without it")
                    self._thinking_ok = False
                    config = make_config(False)
                    continue
                if not retryable or attempt == MAX_ATTEMPTS:
                    raise ProviderError(
                        "Gemini rate limit reached (free tier?)"
                        if code == 429
                        else f"Gemini API error {code}",
                        retryable=retryable,
                    ) from None
            except TimeoutError:
                if attempt == MAX_ATTEMPTS:
                    raise ProviderError("Gemini request timed out", retryable=True) from None
            log.warning("gemini retry", extra={"fields": {"attempt": attempt}})
            await asyncio.sleep(delay)
            delay *= 2
        raise ProviderError("unreachable")

    async def decide(self, prompt: str, screenshot_jpeg: bytes | None) -> AgentDecision:
        from google.genai import types

        contents: list[Any] = [prompt]
        if screenshot_jpeg:
            contents.append(types.Part.from_bytes(data=screenshot_jpeg, mime_type="image/jpeg"))
        raw = await self._generate(
            self.text_model, contents, DECISION_RESPONSE_SCHEMA, SYSTEM_INSTRUCTION, "LOW"
        )
        try:
            return AgentDecision.model_validate_json(raw)
        except ValidationError:
            raise ProviderError("model returned an invalid decision") from None

    async def transcribe(self, audio: bytes, mime_type: str) -> Transcript:
        from google.genai import types

        contents: list[Any] = [
            types.Part.from_bytes(data=audio, mime_type=mime_type),
            "Transcribe this audio.",
        ]
        raw = await self._generate(
            self.transcribe_model,
            contents,
            TRANSCRIPT_RESPONSE_SCHEMA,
            TRANSCRIBE_INSTRUCTION,
            "MINIMAL",
        )
        try:
            return Transcript.model_validate_json(raw)
        except ValidationError:
            raise ProviderError("model returned an invalid transcript") from None
