"""Claude through the user's own (paid) Anthropic API key, with the official SDK."""

from __future__ import annotations

import asyncio
import base64
import logging
import threading
from collections.abc import Callable
from typing import Any

from jarvis_desktop import proxy
from jarvis_desktop.ai.models import DECISION_RESPONSE_SCHEMA, AgentDecision, Transcript, strict
from jarvis_desktop.ai.openrouter import extract_json, parse_decision
from jarvis_desktop.ai.prompts import SYSTEM_INSTRUCTION
from jarvis_desktop.ai.provider import ProviderError, no_credit

log = logging.getLogger(__name__)

BASE_URL = "https://api.anthropic.com"
BILLING = "platform.claude.com/settings/billing"
ANSWER_TIMEOUT_S = 60.0
DECIDE_BUDGET_S = 100.0
MAX_OUTPUT_TOKENS = 16000  # thinking counts, too
# On a refusal by its safety check, Anthropic lets another of its models answer in the
# same request. Not every model has this.
FALLBACK_BETA = "server-side-fallback-2026-07-01"
WITH_FALLBACK = ("claude-opus-5-5", "claude-opus-5-6", "claude-sonnet-5-5", "claude-sonnet-5-6")


class ClaudeProvider:
    name = "claude"
    can_listen = False

    def __init__(self, api_key: str, model: str, http_client: Any = None) -> None:
        self._key = api_key  # only in memory; never logged
        self._http = http_client
        self._made: Any = None
        self._making = threading.Lock()
        self.model = model
        self.decide_budget_s = DECIDE_BUDGET_S
        self.transcribe_budget_s = 0.0
        self.alone = True
        # The SDK has thousands of files and takes seconds to load. The window does not wait.
        threading.Thread(target=self.connect, name="claude-sdk", daemon=True).start()

    def connect(self) -> Any:
        """The SDK's client. Blocks while the SDK is being loaded."""
        with self._making:
            if self._made is None:
                import anthropic

                self._made = anthropic.AsyncAnthropic(
                    api_key=self._key,
                    base_url=BASE_URL,  # not where a setting of another program points
                    max_retries=1,
                    timeout=ANSWER_TIMEOUT_S,
                    http_client=self._http
                    or anthropic.DefaultAsyncHttpxClient(trust_env=proxy.usable()),
                )
            return self._made

    def _error(self, e: Exception) -> ProviderError:
        import anthropic

        if isinstance(e, TimeoutError | anthropic.APITimeoutError):
            return ProviderError("Claude request timed out", retryable=True)
        if isinstance(e, anthropic.AuthenticationError):
            return ProviderError("Claude rejected the API key", unavailable=True)
        if isinstance(e, anthropic.APIStatusError):
            if no_credit(e.status_code, e.message):
                return ProviderError(
                    f"Your Claude account has no credit left. Add some at {BILLING}",
                    unavailable=True,
                )
            if isinstance(e, anthropic.NotFoundError):
                return ProviderError(f"Claude has no model {self.model} for this key")
            if isinstance(e, anthropic.RateLimitError):
                return ProviderError(
                    "Claude's limit for this key is reached. Try again in a minute.",
                    retryable=True,
                )
            log.warning("claude refused a request", extra={"fields": {"status": e.status_code}})
            return ProviderError(
                f"Claude API error {e.status_code}", retryable=e.status_code >= 500
            )
        log.warning("claude connection problem", extra={"fields": {"error": type(e).__name__}})
        return ProviderError(
            "could not reach Claude; check the PC's internet connection", retryable=True
        )

    async def check_key(self) -> None:
        """Raise ProviderError if Anthropic refuses the key (costs nothing)."""
        client = await asyncio.to_thread(self.connect)
        import anthropic

        try:
            await asyncio.wait_for(client.models.retrieve(self.model), 15)
        except (anthropic.AnthropicError, TimeoutError) as e:
            raise self._error(e) from None

    async def check(self) -> dict[str, Any]:
        try:
            await self.check_key()
        except ProviderError as e:
            return {self.model: {"ok": False, "error": str(e)}}
        return {self.model: {"ok": True, "sees_screen": True, "hears_voice": False}}

    async def _ask(
        self, client: Any, content: list[dict[str, Any]], system: str, schema: dict[str, Any]
    ) -> Any:
        more: dict[str, Any] = {}
        if self.model in WITH_FALLBACK:
            more = {"betas": [FALLBACK_BETA], "fallbacks": "default"}
        return await client.beta.messages.create(
            model=self.model,
            max_tokens=MAX_OUTPUT_TOKENS,
            system=[
                {
                    "type": "text",
                    "text": system,
                    "cache_control": {"type": "ephemeral"},  # the same at every step: cheaper
                }
            ],
            messages=[{"role": "user", "content": content}],
            output_config={
                "effort": "low",  # one desktop action at a time needs little thinking
                "format": {"type": "json_schema", "schema": strict(schema)},
            },
            **more,
        )

    async def decide(
        self, prompt: str, screenshot_jpeg: bytes | None, closeup_jpeg: bytes | None = None
    ) -> AgentDecision:
        content: list[dict[str, Any]] = [
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": "image/jpeg",
                    "data": base64.b64encode(picture).decode(),
                },
            }
            for picture in (screenshot_jpeg, closeup_jpeg)
            if picture
        ]
        content.append({"type": "text", "text": prompt})
        decision = await self._answer(
            content, SYSTEM_INSTRUCTION, DECISION_RESPONSE_SCHEMA, parse_decision
        )
        if decision is None:
            raise ProviderError("model returned an invalid decision")
        return decision

    async def ask(self, system: str, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        content = [{"type": "text", "text": prompt}]
        answer = await self._answer(content, system, schema, extract_json)
        if answer is None:
            raise ProviderError("model returned an invalid answer")
        return answer

    async def _answer[T](
        self,
        content: list[dict[str, Any]],
        system: str,
        schema: dict[str, Any],
        read: Callable[[str], T | None],
    ) -> T | None:
        client = await asyncio.to_thread(self.connect)
        import anthropic

        try:
            async with asyncio.timeout(self.decide_budget_s):
                for _ in range(2):  # one unusable answer should not end the whole task
                    answer = await self._ask(client, content, system, schema)
                    if answer.stop_reason == "refusal":
                        raise ProviderError("Claude declined this request")
                    if answer.stop_reason == "end_turn":
                        texts = [b.text for b in answer.content if b.type == "text"]
                        found = read(texts[-1]) if texts else None
                        if found is not None:
                            return found
                    log.warning(
                        "claude gave no usable answer",
                        extra={"fields": {"stop_reason": str(answer.stop_reason)}},
                    )
        except (anthropic.AnthropicError, TimeoutError) as e:
            raise self._error(e) from None
        return None

    async def transcribe(
        self, audio: bytes, mime_type: str, language: str | None = None
    ) -> Transcript:
        raise ProviderError(
            "Claude cannot listen. Type instead, or add a free Gemini key in the JARVIS "
            "window; it then hears your voice."
        )
