"""Agent configuration from environment variables (see .env.example).

Phase 1 hard rule: the API may only bind to a loopback address.
"""

from __future__ import annotations

import ipaddress
import os
import re
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path


class ConfigError(ValueError):
    pass


def default_data_dir(env: Mapping[str, str]) -> Path:
    if sys.platform == "win32" and env.get("LOCALAPPDATA"):
        return Path(env["LOCALAPPDATA"]) / "Jarvis"
    base = env.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(base) / "jarvis"


def validate_bind_host(host: str) -> str:
    """Return the host if it is a literal loopback IP, else raise ConfigError.

    Hostnames (even "localhost") are rejected so DNS/hosts-file tricks cannot
    widen the bind; 0.0.0.0, ::, LAN and Tailscale IPs are rejected in Phase 1.
    """
    try:
        ip = ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        raise ConfigError(
            f"JARVIS_BIND_HOST must be a literal loopback IP (127.0.0.1 or ::1), got {host!r}"
        ) from None
    if not ip.is_loopback:
        raise ConfigError(
            f"Refusing to bind to non-loopback address {host!r}: Phase 1 is local-only"
        )
    return str(ip)


# Placeholder default from the 2026-12-14 research (docs/GEMINI_INTEGRATION.md);
# the agent checks it against the live model list at startup.
DEFAULT_TEXT_MODEL = "gemini-3.8-flash"

# Hosts the AI may open without asking (search engines / assistants the user
# named). Any other URL the model proposes needs approval, since a URL can
# carry data off the screen.
DEFAULT_AI_URL_HOSTS = (
    "www.google.com",
    "google.com",
    "www.bing.com",
    "duckduckgo.com",
    "chatgpt.com",
)

_HOSTNAME_RE = re.compile(
    r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)+$"
)


def validate_public_hostname(name: str) -> str:
    host = name.strip().lower()
    if not _HOSTNAME_RE.match(host):
        raise ConfigError(f"JARVIS_PUBLIC_HOSTNAMES entry {name!r} is not a hostname")
    return host


def _model(env: Mapping[str, str], key: str, default: str) -> str:
    value = env.get(key) or default
    if not re.fullmatch(r"[a-z0-9][a-z0-9.\-]{1,80}", value):
        raise ConfigError(f"{key} must be a model id like 'gemini-x.y-flash'")
    return value


def _bool(env: Mapping[str, str], key: str, default: bool) -> bool:
    raw = env.get(key)
    if raw is None or raw == "":
        return default
    if raw.lower() in {"1", "true", "yes", "on"}:
        return True
    if raw.lower() in {"0", "false", "no", "off"}:
        return False
    raise ConfigError(f"{key} must be true/false, got {raw!r}")


def _int(env: Mapping[str, str], key: str, default: int, lo: int, hi: int) -> int:
    raw = env.get(key)
    if raw is None or raw == "":
        return default
    try:
        value = int(raw)
    except ValueError:
        raise ConfigError(f"{key} must be an integer") from None
    if not lo <= value <= hi:
        raise ConfigError(f"{key} must be between {lo} and {hi}")
    return value


@dataclass(frozen=True)
class Settings:
    bind_host: str = "127.0.0.1"
    port: int = 8765
    log_level: str = "INFO"
    data_dir: Path = Path(".")
    apps_file: Path | None = None
    dev_mode: bool = False
    audit_verbose: bool = False
    screenshot_max_width: int = 1600
    tool_timeout_s: int = 30
    # Extra Host header values accepted (e.g. the Tailscale Serve name). These
    # never change what the agent binds to: it always listens on loopback.
    public_hostnames: tuple[str, ...] = ()
    gemini_text_model: str = DEFAULT_TEXT_MODEL
    gemini_transcribe_model: str = DEFAULT_TEXT_MODEL
    planner_send_screenshot: bool = True
    max_task_steps: int = 25
    approval_timeout_s: int = 120
    ai_click_approval: str = "always"  # "always" | "risky"
    ai_url_allowlist: tuple[str, ...] = DEFAULT_AI_URL_HOSTS

    @property
    def db_path(self) -> Path:
        return self.data_dir / "jarvis.db"

    @property
    def audit_path(self) -> Path:
        return self.data_dir / "logs" / "audit.jsonl"

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        env = os.environ if env is None else env
        data_dir = (
            Path(env["JARVIS_DATA_DIR"]) if env.get("JARVIS_DATA_DIR") else default_data_dir(env)
        )
        apps_file_raw = env.get("JARVIS_APPS_FILE")
        apps_file = Path(apps_file_raw) if apps_file_raw else data_dir / "apps.toml"
        level = env.get("JARVIS_LOG_LEVEL", "INFO").upper()
        if level not in {"DEBUG", "INFO", "WARNING", "ERROR"}:
            raise ConfigError("JARVIS_LOG_LEVEL must be DEBUG, INFO, WARNING or ERROR")
        # These must stay off in Phase 1; refuse to start if someone enables them.
        for flag in ("JARVIS_ALLOW_SHELL", "JARVIS_ALLOW_FILE_DELETE"):
            if _bool(env, flag, False):
                raise ConfigError(f"{flag}=true is not supported: no shell/file tools exist")
        if not _bool(env, "JARVIS_REQUIRE_APPROVAL_FOR_EXTERNAL_ACTIONS", True):
            raise ConfigError("JARVIS_REQUIRE_APPROVAL_FOR_EXTERNAL_ACTIONS=false is not supported")
        hostnames = tuple(
            validate_public_hostname(h)
            for h in env.get("JARVIS_PUBLIC_HOSTNAMES", "").split(",")
            if h.strip()
        )
        click_mode = env.get("JARVIS_AI_CLICK_APPROVAL", "always").lower()
        url_hosts = tuple(
            validate_public_hostname(h)
            for h in env.get("JARVIS_AI_URL_ALLOWLIST", ",".join(DEFAULT_AI_URL_HOSTS)).split(",")
            if h.strip()
        )
        if click_mode not in {"risky", "always"}:
            raise ConfigError("JARVIS_AI_CLICK_APPROVAL must be 'risky' or 'always'")
        return cls(
            public_hostnames=hostnames,
            gemini_text_model=_model(env, "GEMINI_TEXT_MODEL", DEFAULT_TEXT_MODEL),
            gemini_transcribe_model=_model(
                env, "GEMINI_TRANSCRIBE_MODEL", _model(env, "GEMINI_TEXT_MODEL", DEFAULT_TEXT_MODEL)
            ),
            planner_send_screenshot=_bool(env, "JARVIS_PLANNER_SEND_SCREENSHOT", True),
            max_task_steps=_int(env, "JARVIS_MAX_TASK_STEPS", 25, 1, 100),
            approval_timeout_s=_int(env, "JARVIS_APPROVAL_TIMEOUT_S", 120, 15, 900),
            ai_click_approval=click_mode,
            ai_url_allowlist=url_hosts,
            bind_host=validate_bind_host(env.get("JARVIS_BIND_HOST", "127.0.0.1")),
            port=_int(env, "JARVIS_PORT", 8765, 1024, 65535),
            log_level=level,
            data_dir=data_dir,
            apps_file=apps_file,
            dev_mode=_bool(env, "JARVIS_DEV_MODE", False),
            audit_verbose=_bool(env, "JARVIS_AUDIT_VERBOSE", False),
            screenshot_max_width=_int(env, "JARVIS_SCREENSHOT_MAX_WIDTH", 1600, 320, 7680),
            tool_timeout_s=_int(env, "JARVIS_TOOL_TIMEOUT_S", 30, 1, 120),
        )
