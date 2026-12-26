"""AI key lookup: environment first, then the OS credential store.

``keyring`` stores the keys: in Windows Credential Manager, or on Linux in the store of
the desktop (GNOME Keyring, KWallet) that speaks the Secret Service protocol. A key is never
written to config files, logs, or sent to the phone.
"""

from __future__ import annotations

import os
import sys
import unicodedata
from collections.abc import Mapping
from contextlib import closing

SERVICE = "jarvis-desktop"
GEMINI = "gemini"
OPENROUTER = "openrouter"
CLAUDE = "claude"
OPENAI = "openai"
GROK = "grok"
OTHER = "other"  # any service that speaks OpenAI's dialect; its address is in the settings
# AI service -> (name shown to people, environment variable, name in the store), in the
# order JARVIS asks them: who pays for one wants it used. The variables of paid services
# have names of our own: many PCs have an OPENAI_API_KEY for another program, and using
# that one would cost money and send the screen there without being asked.
AI_SERVICES = {
    CLAUDE: ("Claude", "JARVIS_CLAUDE_KEY", "anthropic_api_key"),
    OPENAI: ("OpenAI", "JARVIS_OPENAI_KEY", "openai_api_key"),
    GROK: ("Grok", "JARVIS_GROK_KEY", "xai_api_key"),
    OTHER: ("another AI service", "JARVIS_OTHER_AI_KEY", "other_api_key"),
    GEMINI: ("Google Gemini", "GEMINI_API_KEY", "gemini_api_key"),
    OPENROUTER: ("OpenRouter", "OPENROUTER_API_KEY", "openrouter_api_key"),
}


def service_name(service: str) -> str:
    return AI_SERVICES[service][0]


def clean_key(key: str) -> str:
    """The key without what copying from a web page or a document can add to it."""
    return "".join(c for c in key if unicodedata.category(c) != "Cf").strip()


def detect_service(key: str, page: str | None = None) -> str | None:
    """Which AI service a pasted key belongs to; None if JARVIS cannot use it.

    ``page``: the service whose page it was pasted on. It decides where the key does not say.
    """
    key = clean_key(key)
    if len(key) < 20 or not key.isascii() or any(c.isspace() for c in key):
        return None
    if key.startswith("sk-or-"):
        return OPENROUTER
    if key.startswith("sk-ant-"):
        return CLAUDE
    if key.startswith(("AIza", "AQ.")):
        return GEMINI
    if key.startswith("xai-"):
        return GROK
    if key.startswith(("sk-proj-", "sk-svcacct-")) or "T3BlbkFJ" in key:
        return OPENAI
    if page in (CLAUDE, OPENAI, GROK):  # its service will say whether it is one
        return page
    if key.startswith(("sk-", "sk_", "gsk_")):  # DeepSeek, OpenCode, Groq, ...
        return None
    return GEMINI  # Google has changed its key format before, so do not insist on one


_refused = False  # somebody closed the question for the password of the store


def _look_in_store(name: str) -> str | None:
    import keyring

    if sys.platform != "linux" or (
        type(keyring.get_keyring()).__module__ != "keyring.backends.SecretService"
    ):
        return keyring.get_password(SERVICE, name)
    # keyring makes a store when there is none, and the desktop then asks for a new password.
    # Looking must not do that, and must ask for the password only when a key is in there.
    global _refused
    import secretstorage

    with closing(secretstorage.dbus_init()) as line:
        for item in secretstorage.search_items(line, {"service": SERVICE, "username": name}):
            if item.is_locked() and (_refused or item.unlock()):  # True: it was closed
                _refused = True
                return None
            return str(item.get_secret().decode())
    return None


def get_api_key(env: Mapping[str, str] | None = None, service: str = GEMINI) -> str | None:
    env = os.environ if env is None else env
    _, variable, key_name = AI_SERVICES[service]
    value = clean_key(env.get(variable) or "")
    if value:
        return value
    try:
        stored = _look_in_store(key_name)
    except Exception:  # no store on this PC
        return None
    return clean_key(stored) if stored else None


def get_api_keys() -> dict[str, str]:
    """Every saved AI key, by service."""
    found = {s: get_api_key(service=s) for s in AI_SERVICES}
    return {s: key for s, key in found.items() if key}


def store_api_key(value: str, service: str = GEMINI) -> None:
    global _refused
    import keyring

    _refused = False
    keyring.set_password(SERVICE, AI_SERVICES[service][2], clean_key(value))


def delete_api_key(service: str = GEMINI) -> None:
    import keyring

    name = AI_SERVICES[service][2]
    if _look_in_store(name) is not None:  # else it comes from the environment
        keyring.delete_password(SERVICE, name)
