"""AI key lookup: environment first, then the OS credential store.

On Windows, ``keyring`` stores the keys in Windows Credential Manager. A key
is never written to config files, logs, or sent to the phone.
"""

from __future__ import annotations

import os
import unicodedata
from collections.abc import Mapping

SERVICE = "jarvis-desktop"
GEMINI = "gemini"
OPENROUTER = "openrouter"
# AI service -> (name shown to people, environment variable, name in the store)
AI_SERVICES = {
    GEMINI: ("Google Gemini", "GEMINI_API_KEY", "gemini_api_key"),
    OPENROUTER: ("OpenRouter", "OPENROUTER_API_KEY", "openrouter_api_key"),
}


def service_name(service: str) -> str:
    return AI_SERVICES[service][0]


def clean_key(key: str) -> str:
    """The key without what copying from a web page or a document can add to it."""
    return "".join(c for c in key if unicodedata.category(c) != "Cf").strip()


def detect_service(key: str) -> str | None:
    """Which AI service a pasted key belongs to; None if JARVIS cannot use it."""
    key = clean_key(key)
    if len(key) < 20 or not key.isascii() or any(c.isspace() for c in key):
        return None
    if key.startswith("sk-or-"):
        return OPENROUTER
    if key.startswith(("sk-", "sk_", "gsk_")):  # OpenAI, OpenCode, Anthropic, Groq, ...
        return None
    return GEMINI  # Google has changed its key format before, so do not insist on one


def get_api_key(env: Mapping[str, str] | None = None, service: str = GEMINI) -> str | None:
    env = os.environ if env is None else env
    _, variable, key_name = AI_SERVICES[service]
    value = clean_key(env.get(variable) or "")
    if value:
        return value
    try:
        import keyring
    except ImportError:
        return None
    try:
        stored = keyring.get_password(SERVICE, key_name)
    except Exception:  # no backend available
        return None
    return clean_key(stored) if stored else None


def get_api_keys() -> dict[str, str]:
    """Every saved AI key, by service."""
    found = {s: get_api_key(service=s) for s in AI_SERVICES}
    return {s: key for s, key in found.items() if key}


def store_api_key(value: str, service: str = GEMINI) -> None:
    import keyring

    keyring.set_password(SERVICE, AI_SERVICES[service][2], clean_key(value))


def delete_api_key(service: str = GEMINI) -> None:
    import keyring

    name = AI_SERVICES[service][2]
    if keyring.get_password(SERVICE, name) is not None:  # else it comes from the environment
        keyring.delete_password(SERVICE, name)
