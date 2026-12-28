"""Scripted provider for tests and offline demos."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from jarvis_desktop.ai.models import AgentDecision, Transcript
from jarvis_desktop.ai.provider import ProviderError


@dataclass
class ScriptedProvider:
    decisions: list[AgentDecision | ProviderError | Callable[[str], AgentDecision]] = field(
        default_factory=list
    )
    transcript: Transcript = field(default_factory=lambda: Transcript(text="", language="en"))
    prompts: list[str] = field(default_factory=list)
    screenshots: list[bytes | None] = field(default_factory=list)
    closeups: list[bytes | None] = field(default_factory=list)
    answers: list[Any] = field(default_factory=list)  # for ask(): a dict, an error, a function
    name: str = "scripted"
    # Answer the agent's proof check for "done" without a scripted decision.
    confirm_done: bool = True
    listened_for: str | None = None
    _done: AgentDecision | None = None

    async def decide(
        self, prompt: str, screenshot_jpeg: bytes | None, closeup_jpeg: bytes | None = None
    ) -> AgentDecision:
        self.prompts.append(prompt)
        self.screenshots.append(screenshot_jpeg)
        self.closeups.append(closeup_jpeg)
        if self.confirm_done and self._done is not None and "PROOF CHECK:" in prompt:
            confirmed, self._done = self._done, None
            return confirmed.model_copy(update={"evidence": "question"})
        if not self.decisions:
            return AgentDecision(status="cannot_do", summary="script exhausted")
        item = self.decisions.pop(0)
        if isinstance(item, ProviderError):
            raise item
        decision = item(prompt) if callable(item) else item
        self._done = decision if decision.status == "done" else None
        return decision

    async def transcribe(
        self, audio: bytes, mime_type: str, language: str | None = None
    ) -> Transcript:
        self.listened_for = language
        return self.transcript

    async def ask(self, system: str, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        self.prompts.append(prompt)
        if not self.answers:
            raise ProviderError("script exhausted")
        item = self.answers.pop(0)
        if isinstance(item, Exception):
            raise item
        answer: dict[str, Any] = item(prompt) if callable(item) else item
        return answer

    async def check(self) -> dict[str, Any]:
        return {"scripted": {"ok": True}}
