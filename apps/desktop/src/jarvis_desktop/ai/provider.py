"""Provider interface for the model: one AI service, several at once, or a fake."""

from __future__ import annotations

from typing import Any, Protocol

from jarvis_desktop.ai.models import AgentDecision, Transcript


class ProviderError(Exception):
    def __init__(self, message: str, *, retryable: bool = False, unavailable: bool = False):
        super().__init__(message)
        self.retryable = retryable
        self.unavailable = unavailable


def no_credit(status: int, message: str) -> bool:
    """The key is right, but there is no money on the account."""
    if status == 429 and any(w in message.lower() for w in ("rate limit", "rate_limit")):
        return False  # OpenAI's advice there is to add a payment method
    words = ("credit", "quota", "billing", "balance", "spending limit")
    return status == 402 or (
        status in (400, 403, 429) and any(word in message.lower() for word in words)
    )


class AgentProvider(Protocol):
    name: str

    async def decide(
        self, prompt: str, screenshot_jpeg: bytes | None, closeup_jpeg: bytes | None = None
    ) -> AgentDecision: ...

    async def transcribe(
        self, audio: bytes, mime_type: str, language: str | None = None
    ) -> Transcript: ...

    async def ask(self, system: str, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        """One question in words, answered with one JSON object."""
        ...

    async def check(self) -> dict[str, Any]: ...
