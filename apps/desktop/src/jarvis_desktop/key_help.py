"""How to get a free AI key, step by step. Shown by the window and the setup command."""

from __future__ import annotations

from dataclasses import dataclass

from jarvis_desktop.security.secrets import GEMINI, OPENROUTER


@dataclass(frozen=True)
class KeyHelp:
    title: str
    summary: str
    steps: tuple[str, ...]
    links: tuple[tuple[str, str], ...]  # (button text, page), in the order needed
    note: str


KEY_HELP: dict[str, KeyHelp] = {
    GEMINI: KeyHelp(
        title="Google Gemini",
        summary="Best for voice, Bangla and Banglish. Needs a Google account.",
        steps=(
            "Press the button below and sign in with your Google account.",
            "Press 'Create API key'. If Google asks for a project, create one with any name.",
            "Copy the key.",
            "Come back here, paste it below and press Save key.",
        ),
        links=(("Open the Gemini key page", "https://aistudio.google.com/app/apikey"),),
        note="On the free tier Google may use what JARVIS sends, including pictures of your "
        "screen, to improve its products.",
    ),
    OPENROUTER: KeyHelp(
        title="OpenRouter",
        summary="Free models from many companies with one key. 50 requests a day, which is "
        "about 10 to 15 short tasks.",
        steps=(
            "Press '1. Privacy page', sign in or sign up, and allow free models there. "
            "Some do not answer without this.",
            "Press '2. Key page', then create a key. Any name is fine.",
            "Copy the key right away: OpenRouter shows it only once.",
            "Come back here, paste it below and press Save key.",
        ),
        links=(
            ("1. Privacy page", "https://openrouter.ai/settings/privacy"),
            ("2. Key page", "https://openrouter.ai/settings/keys"),
        ),
        note="JARVIS only uses the free models, never paid ones. Their makers may store what "
        "JARVIS sends, including pictures of your screen, and train on it. Voice is "
        "experimental here; Gemini is the safer choice for it.",
    ),
}
