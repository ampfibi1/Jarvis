"""Logic behind the JARVIS window, kept free of any GUI toolkit so it is testable.

The window hosts the agent (``Runtime``) in a background thread and talks to it
like any local client: over the loopback HTTP API with the per-start token.
That keeps every agent action on the server's own event loop.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qs, quote, urlsplit

import segno

from jarvis_desktop.client import AgentClient
from jarvis_desktop.config import Settings, validate_public_hostname, write_setting

PAIR_SCHEME = "jarvis"
KEY_NOT_USABLE = (
    "This is not a Gemini key or an OpenRouter key (sk-or-...). "
    "OpenCode's free models only run inside OpenCode."
)


def pairing_link(base_url: str, code: str) -> str:
    """What the QR code holds: where the PC is and the one-time code."""
    return f"{PAIR_SCHEME}://pair?u={quote(base_url, safe='')}&c={quote(code, safe='')}"


def parse_pairing_link(link: str) -> tuple[str, str] | None:
    """Inverse of pairing_link (used by tests; the phone has its own parser)."""
    parts = urlsplit(link)
    if parts.scheme != PAIR_SCHEME or parts.netloc != "pair":
        return None
    q = parse_qs(parts.query)
    url, code = q.get("u", [""])[0], q.get("c", [""])[0]
    return (url, code) if url.startswith("https://") and code else None


def qr_matrix(text: str) -> list[list[bool]]:
    """QR modules (True = dark), with the standard 4-module quiet zone."""
    qr = segno.make(text, error="m", micro=False)
    return [[bool(v) for v in row] for row in qr.matrix_iter(border=4)]


@dataclass
class Pairing:
    code: str
    expires_at: float
    link: str | None  # None when no remote address is set up yet


class Controller:
    def __init__(self, settings: Settings, runtime: Any = None) -> None:
        self.settings = settings
        self.runtime = runtime
        self._client: AgentClient | None = None

    @property
    def client(self) -> AgentClient:
        if self._client is None:  # token file exists once the server started
            self._client = AgentClient(self.settings, timeout_s=10)
        return self._client

    # --- AI keys ------------------------------------------------------------
    @staticmethod
    def has_api_key() -> bool:
        from jarvis_desktop.security.secrets import get_api_keys

        return bool(get_api_keys())

    @staticmethod
    def saved_services() -> list[str]:
        """AI services with a saved key, in the order JARVIS asks them."""
        from jarvis_desktop.security.secrets import get_api_keys

        return list(get_api_keys())

    def save_api_key(self, key: str) -> str | None:
        """Check the key with its service and store it. Blocks for a few seconds.

        Returns an error message, or None on success. The service is read off the
        key itself, so pasting it on the wrong page still works.
        """
        from jarvis_desktop.security.secrets import detect_service, store_api_key

        key = key.strip()
        service = detect_service(key)
        if service is None:
            return KEY_NOT_USABLE
        if problem := self.refused(service, key):
            return problem
        try:
            store_api_key(key, service)
        except Exception as e:  # keyring backend unavailable
            return f"Could not save the key ({type(e).__name__})."
        if self.runtime is not None:
            self.runtime.reload_api_key()
        return None

    def refused(self, service: str, key: str) -> str | None:
        """Why the service refuses this key; None if it is fine or cannot be asked now."""
        import asyncio

        from jarvis_desktop.ai.provider import ProviderError
        from jarvis_desktop.runtime import build_provider

        try:
            asyncio.run(build_provider(self.settings, {service: key}).check_key())
        except ProviderError as e:
            return f"{e}. Copy the whole key and try again." if e.unavailable else None
        return None

    def remove_api_key(self, service: str) -> str | None:
        """Delete a saved key; returns an error message or None on success."""
        from jarvis_desktop.security.secrets import AI_SERVICES, delete_api_key, get_api_key

        try:
            delete_api_key(service)
        except Exception as e:
            return f"Could not remove the key ({type(e).__name__})."
        if self.runtime is not None:
            self.runtime.reload_api_key()
        if get_api_key(service=service):
            return f"This key is set by {AI_SERVICES[service][1]} in Windows, not by JARVIS."
        return None

    # --- remote address -----------------------------------------------------
    @property
    def public_url(self) -> str | None:
        names = self.settings.public_hostnames
        if self.runtime is not None:
            names = self.runtime.state.public_hostnames
        return f"https://{names[0]}" if names else None

    def set_public_hostname(self, name: str) -> None:
        name = validate_public_hostname(name)
        write_setting(self.settings.data_dir, "JARVIS_PUBLIC_HOSTNAMES", name)
        if self.runtime is not None:
            self.runtime.set_public_hostnames((name,))
        self.settings = Settings.from_env()

    # --- agent --------------------------------------------------------------
    def status(self) -> dict[str, Any] | None:
        try:
            code, body = self.client.status()
        except Exception:
            return None
        if code != 200 or not isinstance(body, dict):
            return None
        payload = body.get("payload")
        return payload if isinstance(payload, dict) else None

    def stop(self) -> bool:
        code, _ = self.client.stop()
        return code == 200

    def resume(self) -> bool:
        code, _ = self.client.resume()
        return code == 200

    def start_pairing(self) -> Pairing:
        code, body = self.client.request("POST", "/v1/pairing/start")
        if code != 200:
            raise RuntimeError("could not start pairing")
        url = self.public_url
        return Pairing(
            code=str(body["code"]),
            expires_at=time.monotonic() + float(body["expires_in_s"]),
            link=pairing_link(url, str(body["code"])) if url else None,
        )

    def devices(self) -> list[dict[str, Any]]:
        code, body = self.client.request("GET", "/v1/devices")
        if code != 200:
            return []
        return [d for d in body.get("devices", []) if not d.get("revoked_at")]

    def revoke(self, device_id: str) -> bool:
        code, _ = self.client.request("POST", f"/v1/devices/{quote(device_id, safe='')}/revoke")
        return code == 200
