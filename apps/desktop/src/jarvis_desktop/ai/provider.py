"""Provider interface for the model: Gemini, OpenRouter, several at once, or a fake."""

from __future__ import annotations

from typing import Any, Protocol

from jarvis_desktop.ai.models import AgentDecision, Transcript


class ProviderError(Exception):
    def __init__(self, message: str, *, retryable: bool = False, unavailable: bool = False):
        super().__init__(message)
        self.retryable = retryable
        self.unavailable = unavailable


class AgentProvider(Protocol):
    name: str

    async def decide(
        self, prompt: str, screenshot_jpeg: bytes | None, closeup_jpeg: bytes | None = None
    ) -> AgentDecision: ...

    async def transcribe(
        self, audio: bytes, mime_type: str, language: str | None = None
    ) -> Transcript: ...

    async def check(self) -> dict[str, Any]: ...
