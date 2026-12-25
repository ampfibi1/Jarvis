"""Tiny stdlib client for the local agent API (used by the CLI and manual tests)."""

from __future__ import annotations

import http.client
import json
import urllib.error
import urllib.request
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from jarvis_desktop.config import Settings
from jarvis_desktop.security.auth import read_token_file


def open_here(request: str | urllib.request.Request, timeout_s: float) -> Any:
    """Ask the agent on this PC. Never through a proxy, which could not reach it and
    would get to see the token."""
    direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    return direct.open(request, timeout=timeout_s)


class AgentClient:
    def __init__(self, settings: Settings, token: str | None = None, timeout_s: float = 60) -> None:
        host = settings.bind_host
        host = f"[{host}]" if ":" in host else host
        self.base = f"http://{host}:{settings.port}"
        self.token = token if token is not None else read_token_file(settings.data_dir)
        self.timeout_s = timeout_s

    def request(
        self, method: str, path: str, body: dict[str, Any] | None = None
    ) -> tuple[int, Any]:
        return self._request(method, path, body)

    def _request(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
        sound: bytes | None = None,
    ) -> tuple[int, Any]:
        data = json.dumps(body).encode() if body is not None else sound
        kind = "audio/wav" if sound is not None else "application/json"
        req = urllib.request.Request(  # noqa: S310 - fixed http://<loopback> base URL
            self.base + path,
            data=data,
            method=method,
            headers={"Authorization": f"Bearer {self.token}", "Content-Type": kind},
        )
        try:
            with open_here(req, self.timeout_s) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as e:
            try:
                return e.code, json.loads(e.read() or b"null")
            except ValueError:
                raise ConnectionError("another program answered, not JARVIS") from None
        except (http.client.HTTPException, ValueError):
            raise ConnectionError("another program answered, not JARVIS") from None

    def command(
        self, type_: str, payload: dict[str, Any] | None = None, ttl_s: int = 30
    ) -> tuple[int, Any]:
        now = datetime.now(UTC)
        env = {
            "protocol": 1,
            "request_id": str(uuid.uuid4()),
            "issued_at": now.isoformat(),
            "expires_at": (now + timedelta(seconds=ttl_s)).isoformat(),
            "type": type_,
            "payload": payload or {},
        }
        return self._request("POST", "/v1/commands", env)

    def transcribe(self, sound: bytes) -> tuple[int, Any]:
        """The words in a WAV recording."""
        return self._request("POST", "/v1/transcribe", sound=sound)

    def invoke(self, tool: str, args: dict[str, Any] | None = None) -> tuple[int, Any]:
        return self.command("tool.invoke", {"tool": tool, "args": args or {}})

    def status(self) -> tuple[int, Any]:
        return self._request("GET", "/v1/status")

    def tools(self) -> tuple[int, Any]:
        return self._request("GET", "/v1/tools")

    def stop(self) -> tuple[int, Any]:
        return self._request("POST", "/v1/stop")

    def resume(self) -> tuple[int, Any]:
        return self.command("resume")
