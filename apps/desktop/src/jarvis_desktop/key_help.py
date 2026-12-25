"""How to get an AI key, step by step. Shown by the window and the setup command."""

from __future__ import annotations

from dataclasses import dataclass

from jarvis_desktop.security.secrets import CLAUDE, GEMINI, GROK, OPENAI, OPENROUTER, OTHER


@dataclass(frozen=True)
class KeyHelp:
    title: str
    summary: str
    steps: tuple[str, ...]
    links: tuple[tuple[str, str], ...]  # (button text, page), in the order needed
    note: str
    # Who pays also chooses: (model, what it is good for), the recommended one first.
    models: tuple[tuple[str, str], ...] = ()
    paid: bool = False


_PAID_NOTE = (
    "You pay the company for what JARVIS uses: every step of a task sends it a picture of your "
    "screen. Set a spending limit on its billing page. When it cannot answer, your other saved "
    "keys take over."
)
_CREATE = "Press '2. Key page', then create a key. Any name is fine."
_COPY = "Copy the key right away: it is shown only once."
_SAVE = "Come back here, paste it below and press Save."

# Services that work with the "Another AI service" page. Any other address can be typed.
OTHER_ADDRESSES = (
    "https://openrouter.ai/api/v1",
    "https://api.deepseek.com/v1",
    "https://api.mistral.ai/v1",
    "https://api.moonshot.ai/v1",
    "https://api.groq.com/openai/v1",
    "https://api.together.ai/v1",
    "https://api.fireworks.ai/inference/v1",
)

KEY_HELP: dict[str, KeyHelp] = {
    GEMINI: KeyHelp(
        title="Google Gemini",
        summary="Best for voice, in any language. Needs a Google account.",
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
    CLAUDE: KeyHelp(
        title="Claude",
        summary="From Anthropic. It cannot hear: for voice, add a free Gemini key as well.",
        steps=(
            "Press '1. Billing page', sign in or sign up, and buy some credit. Some Claude plans "
            "include credit for this, which you claim on claude.ai.",
            _CREATE,
            _COPY,
            _SAVE,
        ),
        links=(
            ("1. Billing page", "https://platform.claude.com/settings/billing"),
            ("2. Key page", "https://platform.claude.com/settings/keys"),
        ),
        note=_PAID_NOTE,
        models=(
            ("claude-opus-5-6", "Recommended"),
            ("claude-sonnet-5-6", "Cheaper"),
            ("claude-haiku-5-5", "Cheapest"),
        ),
        paid=True,
    ),
    OPENAI: KeyHelp(
        title="OpenAI",
        summary="The company of ChatGPT and Codex. Understands voice, too.",
        steps=(
            "Press '1. Billing page', sign in or sign up, and buy some credit. ChatGPT plans are "
            "billed separately.",
            _CREATE,
            _COPY,
            _SAVE,
        ),
        links=(
            ("1. Billing page", "https://platform.openai.com/settings/organization/billing"),
            ("2. Key page", "https://platform.openai.com/api-keys"),
        ),
        note=_PAID_NOTE,
        models=(
            ("gpt-6.2-sol", "Recommended"),
            ("gpt-6.3-astra", "Strongest, expensive"),
            ("gpt-6-luna", "Cheapest"),
        ),
        paid=True,
    ),
    GROK: KeyHelp(
        title="Grok",
        summary="From xAI. Understands voice, too.",
        steps=(
            "Press the button below, sign in or sign up, and buy some credit there. Grok and X "
            "plans are billed separately.",
            "Open the API keys there and create one. Any name is fine.",
            _COPY,
            _SAVE,
        ),
        links=(("Open the xAI console", "https://console.x.ai"),),
        note=_PAID_NOTE,
        models=(("grok-4.7", "Recommended"), ("grok-4.3", "Cheaper")),
        paid=True,
    ),
    OTHER: KeyHelp(
        title="Another AI service",
        summary="DeepSeek, Mistral, Kimi, paid models of OpenRouter, and every other service "
        "that works like OpenAI's.",
        steps=(
            "Create a key on the website of the service.",
            "Choose its address below, or paste it. The website calls it 'base URL'.",
            "Paste the key, press Search and choose a model that sees pictures.",
        ),
        links=(("OpenRouter's models", "https://openrouter.ai/models?input_modalities=image"),),
        note=_PAID_NOTE,
        paid=True,
    ),
}
