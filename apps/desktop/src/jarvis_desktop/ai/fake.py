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
    name: str = "scripted"

    async def decide(self, prompt: str, screenshot_jpeg: bytes | None) -> AgentDecision:
        self.prompts.append(prompt)
        self.screenshots.append(screenshot_jpeg)
        if not self.decisions:
            return AgentDecision(status="cannot_do", summary="script exhausted")
        item = self.decisions.pop(0)
        if isinstance(item, ProviderError):
            raise item
        if callable(item):
            return item(prompt)
        return item

    async def transcribe(self, audio: bytes, mime_type: str) -> Transcript:
        return self.transcript

    async def check(self) -> dict[str, Any]:
        return {"scripted": {"ok": True}}
