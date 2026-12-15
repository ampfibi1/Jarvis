"""Gemini API key lookup: environment first, then the OS credential store.

On Windows, ``keyring`` stores the key in Windows Credential Manager. The key
is never written to config files, logs, or sent to the phone.
"""

from __future__ import annotations

import os
from collections.abc import Mapping

SERVICE = "jarvis-desktop"
KEY_NAME = "gemini_api_key"


def get_api_key(env: Mapping[str, str] | None = None) -> str | None:
    env = os.environ if env is None else env
    value = (env.get("GEMINI_API_KEY") or "").strip()
    if value:
        return value
    try:
        import keyring
    except ImportError:
        return None
    try:
        stored = keyring.get_password(SERVICE, KEY_NAME)
    except Exception:  # no backend available
        return None
    return stored.strip() if stored else None


def store_api_key(value: str) -> None:
    import keyring

    keyring.set_password(SERVICE, KEY_NAME, value.strip())


def delete_api_key() -> None:
    import keyring

    keyring.delete_password(SERVICE, KEY_NAME)
