"""Uses several AI services as one: if the first cannot answer, the next one does."""

from __future__ import annotations

import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any

from jarvis_desktop.ai.models import AgentDecision, Transcript
from jarvis_desktop.ai.provider import AgentProvider, ProviderError

log = logging.getLogger(__name__)

COOLDOWN_S = 300.0


class MultiProvider:
    def __init__(
        self, providers: list[AgentProvider], clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.providers = providers
        self.can_listen = any(getattr(p, "can_listen", True) for p in providers)
        self.name = "+".join(p.name for p in providers)
        self._clock = clock
        # (service, kind of request) -> ask the others first until then
        self._cooldown: dict[tuple[str, str], float] = {}

    async def _first[T](
        self,
        kind: str,
        providers: list[AgentProvider],
        call: Callable[[AgentProvider], Awaitable[T]],
    ) -> T:
        now = self._clock()
        order = sorted(providers, key=lambda p: self._cooldown.get((p.name, kind), 0.0) > now)
        errors: list[ProviderError] = []
        for provider in order:
            try:
                result = await call(provider)
            except ProviderError as e:
                errors.append(e)
                self._cooldown[(provider.name, kind)] = self._clock() + COOLDOWN_S
                log.warning(
                    "AI service failed",
                    extra={"fields": {"service": provider.name, "error": str(e)}},
                )
                continue
            self._cooldown.pop((provider.name, kind), None)
            return result
        raise ProviderError(
            " / ".join(dict.fromkeys(str(e) for e in errors)),
            retryable=any(e.retryable for e in errors),
            unavailable=all(e.unavailable for e in errors),
        )

    async def decide(
        self, prompt: str, screenshot_jpeg: bytes | None, closeup_jpeg: bytes | None = None
    ) -> AgentDecision:
        return await self._first(
            "decide", self.providers, lambda p: p.decide(prompt, screenshot_jpeg, closeup_jpeg)
        )

    async def transcribe(
        self, audio: bytes, mime_type: str, language: str | None = None
    ) -> Transcript:
        # Gemini first: it knows the most languages, and when nobody spoke.
        able = [p for p in self.providers if getattr(p, "can_listen", True)]
        able.sort(key=lambda p: p.name != "gemini")
        return await self._first(
            "transcribe",
            able or self.providers,
            lambda p: p.transcribe(audio, mime_type, language),
        )

    async def ask(self, system: str, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        return await self._first("ask", self.providers, lambda p: p.ask(system, prompt, schema))

    async def check(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for p in self.providers:
            out.update(await p.check())
        return out
