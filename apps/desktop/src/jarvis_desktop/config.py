"""Agent configuration from environment variables (see .env.example).

Phase 1 hard rule: the API may only bind to a loopback address.
"""

from __future__ import annotations

import ipaddress
import os
import re
import sys
import threading
import time
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from jarvis_desktop.languages import OWN_NAMES


class ConfigError(ValueError):
    pass


def default_data_dir(env: Mapping[str, str]) -> Path:
    if sys.platform == "win32" and env.get("LOCALAPPDATA"):
        return Path(env["LOCALAPPDATA"]) / "Jarvis"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Jarvis"
    base = env.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(base) / "jarvis"


SETTINGS_FILE_NAME = "settings.env"
# Keys the settings file may set. Never secrets: the AI keys live in
# Windows Credential Manager; the data dir cannot point at itself.
FILE_KEYS = frozenset(
    {
        "JARVIS_PUBLIC_HOSTNAMES",
        "JARVIS_PORT",
        "JARVIS_LOG_LEVEL",
        "JARVIS_APPS_FILE",
        "JARVIS_SCREENSHOT_MAX_WIDTH",
        "JARVIS_TOOL_TIMEOUT_S",
        "JARVIS_AUDIT_VERBOSE",
        "GEMINI_TEXT_MODEL",
        "GEMINI_TRANSCRIBE_MODEL",
        "GEMINI_FALLBACK_MODELS",
        "OPENROUTER_MODELS",
        "CLAUDE_MODEL",
        "OPENAI_MODEL",
        "GROK_MODEL",
        "JARVIS_OTHER_AI_URL",
        "JARVIS_OTHER_AI_MODEL",
        "JARVIS_PLANNER_SEND_SCREENSHOT",
        "JARVIS_MAX_TASK_STEPS",
        "JARVIS_APPROVAL_TIMEOUT_S",
        "JARVIS_AI_CLICK_APPROVAL",
        "JARVIS_AI_URL_ALLOWLIST",
        "JARVIS_LOCAL_AI_URL",
        "JARVIS_LOCAL_AI_MODEL",
        "JARVIS_ISLAND",
        "JARVIS_PC_VOICE",
        "JARVIS_SPEAK",
        "JARVIS_LANGUAGE",
        "JARVIS_FULL_ACCESS",
        "JARVIS_HANDED_TO",
        "JARVIS_AUTO_UPDATE",
        "JARVIS_ISLAND_PLACE",  # up to 0.8 the bar could be moved: still in some files, unused
        "JARVIS_RELAY_URL",
        "JARVIS_DIRECT",
    }
)


def read_text(path: Path) -> str:
    """A file the user may have written, with or without Notepad's mark at the start."""
    try:
        return path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raise ConfigError(f"{path} must be saved as UTF-8") from None
    except OSError as e:
        raise ConfigError(f"cannot read {path}: {e.strerror}") from None


def read_settings_file(path: Path) -> dict[str, str]:
    """Parse KEY=VALUE lines (``#`` comments). Unknown keys are an error."""
    if not path.is_file():
        return {}
    values: dict[str, str] = {}
    for n, raw in enumerate(read_text(path).splitlines(), 1):
        line = raw.strip().strip("\0")  # zeros: what a power cut can leave of a file
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        key = key.strip()
        if not sep or key not in FILE_KEYS:
            raise ConfigError(f"{path.name} line {n}: unsupported setting {key!r}")
        values[key] = value.strip().strip('"')
    return values


ONLY_IN_FILE = frozenset({"CLAUDE_MODEL", "OPENAI_MODEL", "GROK_MODEL"})

_writing = threading.Lock()


def make_folder(path: Path) -> None:
    """A file that is in its place is kept under another name."""
    if path.is_file():
        path.replace(path.with_name(path.name + ".file"))
    path.mkdir(parents=True, exist_ok=True)


def write_setting(data_dir: Path, key: str, value: str) -> Path:
    """Set one key in the settings file, keeping the other lines."""
    return write_settings(data_dir, {key: value})


def write_settings(data_dir: Path, values: Mapping[str, str]) -> Path:
    """Set several keys, all of them or, if that fails, none."""
    with _writing:  # two at once would lose one of them
        return _write_settings(data_dir, values)


def _write_settings(data_dir: Path, values: Mapping[str, str]) -> Path:
    for key, value in values.items():
        if key not in FILE_KEYS:
            raise ConfigError(f"unsupported setting {key!r}")
        if "\n" in value or "\r" in value:
            raise ConfigError("setting values must be one line")
    path = data_dir / SETTINGS_FILE_NAME
    data_dir.mkdir(parents=True, exist_ok=True)
    lines = read_text(path).replace("\0", "").splitlines() if path.is_file() else []
    out = [ln for ln in lines if ln.partition("=")[0].strip() not in values]
    out += [f"{key}={value}" for key, value in values.items()]
    text = "\n".join(out) + "\n"
    new = path.with_name(path.name + ".new")  # a full disk must not cost the old ones
    for _ in range(10):
        try:
            with new.open("w", encoding="utf-8") as f:
                f.write(text)
                f.flush()
                os.fsync(f.fileno())  # or a power cut leaves an empty file
            os.replace(new, path)
            return path
        except PermissionError:  # a virus scanner has one of them open for a moment
            time.sleep(0.05)
    path.write_text(text, encoding="utf-8")
    return path


def validate_bind_host(host: str) -> str:
    """Return the host if it is a literal loopback IP, else raise ConfigError.

    Hostnames (even "localhost") are rejected so DNS/hosts-file tricks cannot
    widen the bind; 0.0.0.0, :: and LAN addresses are rejected. Phones come
    through jarvis_desktop.link.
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


# The relay that connects phones which are not on the same Wi-Fi. It passes on sealed
# bytes and cannot read them; its source is in relay/. Paired phones know only this
# address: a change cuts them off until they are paired again.
DEFAULT_RELAY = "https://jarvis-relay.abdullahtamjid189.workers.dev"


def validate_relay(raw: str) -> str:
    """The relay's address without a path; "" for "off". Plain http only on this PC."""
    raw = raw.strip().rstrip("/")
    if raw.lower() in ("", "off"):
        return ""
    try:
        parts = urlsplit(raw)
        host, _ = parts.hostname or "", parts.port
    except ValueError:
        host = ""
    local = host in ("127.0.0.1", "localhost")
    if (
        not host
        or parts.scheme not in (("https", "http") if local else ("https",))
        or f"{parts.scheme}://{parts.netloc}" != raw
        or "@" in parts.netloc
    ):
        raise ConfigError(f"JARVIS_RELAY_URL must look like https://relay.example.com, got {raw!r}")
    return raw.lower()


# Paid models, used only with a key of the user's own. Checked on 2026-12-26.
DEFAULT_CLAUDE_MODEL = "claude-opus-5-6"
DEFAULT_OPENAI_MODEL = "gpt-6.2-sol"
DEFAULT_GROK_MODEL = "grok-4.7"
# Placeholder default from the 2026-12-14 research (docs/GEMINI_INTEGRATION.md);
# the agent checks it against the live model list at startup.
DEFAULT_TEXT_MODEL = "gemini-3.8-flash"
# Asked, in this order, only while the main model is overloaded, slow or rate
# limited. Same Google API and key.
DEFAULT_FALLBACK_MODELS = ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite")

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


_MODEL_RE = re.compile(r"[a-z0-9][a-z0-9.\-]{1,80}")


def _model(env: Mapping[str, str], key: str, default: str) -> str:
    value = env.get(key) or default
    if not _MODEL_RE.fullmatch(value):
        raise ConfigError(f"{key} must be a model id like 'gemini-x.y-flash'")
    return value


def _models(env: Mapping[str, str], key: str, default: tuple[str, ...]) -> tuple[str, ...]:
    """Comma-separated model ids; set but empty means none."""
    raw = env.get(key)
    if raw is None:
        return default
    values = tuple(v.strip() for v in raw.split(",") if v.strip())
    if not all(_MODEL_RE.fullmatch(v) for v in values):
        raise ConfigError(f"{key} must be model ids separated by commas")
    return values


_FREE_MODEL_RE = re.compile(
    r"[a-z0-9][a-z0-9.\-]{0,60}/[a-z0-9][a-z0-9.\-]{0,80}:free|openrouter/free"
)


def _free_models(env: Mapping[str, str], key: str) -> tuple[str, ...]:
    """OpenRouter model ids; paid ones are refused so JARVIS cannot cost money."""
    values = tuple(v.strip() for v in env.get(key, "").split(",") if v.strip())
    if not all(_FREE_MODEL_RE.fullmatch(v) for v in values):
        raise ConfigError(f"{key} must be free OpenRouter models, like 'vendor/model:free'")
    return values


def validate_local_ai_url(url: str) -> str:
    """The address of the user's own AI server, e.g. http://127.0.0.1:11434/v1.

    Pictures of the screen go there, so without encryption only this computer and
    the home network are accepted.
    """
    url = url.strip().rstrip("/")
    try:
        parts = urlsplit(url)
        host, _ = parts.hostname or "", parts.port
    except ValueError:
        raise ConfigError("JARVIS_LOCAL_AI_URL is not a web address") from None
    if parts.scheme not in ("http", "https") or not host or "@" in parts.netloc:
        raise ConfigError("JARVIS_LOCAL_AI_URL must look like http://127.0.0.1:11434/v1")
    if parts.query or parts.fragment:
        raise ConfigError("JARVIS_LOCAL_AI_URL must not have a ? or # part")
    if parts.scheme == "http" and host != "localhost":
        try:
            near = ipaddress.ip_address(host).is_private
        except ValueError:
            near = False
        if not near:
            raise ConfigError("JARVIS_LOCAL_AI_URL needs https outside your own network")
    return url


_LOCAL_MODEL_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@+\-]{0,150}")


def validate_local_model(name: str) -> str:
    if not _LOCAL_MODEL_RE.fullmatch(name):
        raise ConfigError("JARVIS_LOCAL_AI_MODEL must be a model name like 'gemma3:12b'")
    return name


def _local_ai(env: Mapping[str, str]) -> tuple[str, str] | None:
    """(address, model), or None if the user has no AI of their own."""
    url, model = env.get("JARVIS_LOCAL_AI_URL", ""), env.get("JARVIS_LOCAL_AI_MODEL", "")
    if not url and not model:
        return None
    if not url or not model:
        raise ConfigError("set JARVIS_LOCAL_AI_URL and JARVIS_LOCAL_AI_MODEL together")
    return validate_local_ai_url(url), validate_local_model(model)


def validate_other_ai_url(url: str) -> str:
    """The address of an AI service on the internet. The key and the screen go there."""
    try:
        url = validate_local_ai_url(url)
    except ConfigError:
        url = ""
    if not url.startswith("https://"):
        raise ConfigError("The address must look like https://api.example.com/v1")
    return url


def _other_ai(env: Mapping[str, str]) -> tuple[str, str] | None:
    """(address, model) of a service JARVIS has no page for, or None."""
    url, model = env.get("JARVIS_OTHER_AI_URL", ""), env.get("JARVIS_OTHER_AI_MODEL", "")
    if not url and not model:
        return None
    if not url or not model:
        raise ConfigError("set JARVIS_OTHER_AI_URL and JARVIS_OTHER_AI_MODEL together")
    return validate_other_ai_url(url), validate_local_model(model)


def _bool(env: Mapping[str, str], key: str, default: bool) -> bool:
    raw = env.get(key)
    if raw is None or raw == "":
        return default
    if raw.lower() in {"1", "true", "yes", "on"}:
        return True
    if raw.lower() in {"0", "false", "no", "off"}:
        return False
    raise ConfigError(f"{key} must be true/false, got {raw!r}")


def _language(env: Mapping[str, str]) -> str:
    tag = env.get("JARVIS_LANGUAGE", "").strip().lower()
    if tag not in ("", *OWN_NAMES):
        raise ConfigError("JARVIS_LANGUAGE must be en, es, ar or hi, or empty for any language")
    return tag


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
    screenshot_max_width: int = 1280
    tool_timeout_s: int = 30
    relay: str = ""  # address of the relay; empty: none
    # Let phones on the same Wi-Fi connect directly. Windows asks once to allow it,
    # so it is on by itself only when there is no relay.
    direct: bool = False
    # Extra Host header values accepted (e.g. the name of a proxy you run). These
    # never change what the agent binds to: it always listens on loopback.
    public_hostnames: tuple[str, ...] = ()
    gemini_text_model: str = DEFAULT_TEXT_MODEL
    gemini_transcribe_model: str = DEFAULT_TEXT_MODEL
    gemini_fallback_models: tuple[str, ...] = DEFAULT_FALLBACK_MODELS
    openrouter_models: tuple[str, ...] = ()  # empty: pick from the current free list
    claude_model: str = DEFAULT_CLAUDE_MODEL
    openai_model: str = DEFAULT_OPENAI_MODEL
    grok_model: str = DEFAULT_GROK_MODEL
    other_ai: tuple[str, str] | None = None  # (address, model)
    local_ai: tuple[str, str] | None = None  # (address, model) of the user's own AI
    planner_send_screenshot: bool = True
    max_task_steps: int = 25
    approval_timeout_s: int = 120
    # "app": once per app or website in a task, and before every risky step.
    # "always": also before every click. "risky": only before risky steps.
    ai_click_approval: str = "app"
    # The AI never asks for an OK. Switched on only in the window on the PC.
    full_access: bool = False
    # The only phone that may use JARVIS (its device id); empty: every paired one, and the PC.
    handed_to: str = ""
    ai_url_allowlist: tuple[str, ...] = DEFAULT_AI_URL_HOSTS
    island: bool = True  # the water ball at the top of the screen
    pc_voice: bool = True  # talking with the microphone of the PC: the button and the keys
    speak: bool = True  # say the answers to that aloud
    auto_update: bool = True  # small new versions install themselves (update.py)
    language: str = ""  # en, es, ar or hi; empty: any language, and the window is English

    @property
    def address(self) -> str:
        """Where the API listens, as it is written in a URL."""
        host = f"[{self.bind_host}]" if ":" in self.bind_host else self.bind_host
        return f"{host}:{self.port}"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "jarvis.db"

    @property
    def audit_path(self) -> Path:
        return self.data_dir / "logs" / "audit.jsonl"

    @classmethod
    def from_env(
        cls, env: Mapping[str, str] | None = None, *, settings_file: bool = True
    ) -> Settings:
        """Settings from <data dir>/settings.env, overridden by environment variables."""
        env = os.environ if env is None else env
        data_dir = (
            Path(env["JARVIS_DATA_DIR"]) if env.get("JARVIS_DATA_DIR") else default_data_dir(env)
        )
        if settings_file:
            # A variable with one of these names was set for another program.
            env = {k: v for k, v in env.items() if k not in ONLY_IN_FILE}
            env = {**read_settings_file(data_dir / SETTINGS_FILE_NAME), **env}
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
        click_mode = env.get("JARVIS_AI_CLICK_APPROVAL", "app").lower()
        url_hosts = tuple(
            validate_public_hostname(h)
            for h in env.get("JARVIS_AI_URL_ALLOWLIST", ",".join(DEFAULT_AI_URL_HOSTS)).split(",")
            if h.strip()
        )
        if click_mode not in {"app", "always", "risky"}:
            raise ConfigError("JARVIS_AI_CLICK_APPROVAL must be 'app', 'always' or 'risky'")
        relay = validate_relay(env.get("JARVIS_RELAY_URL", DEFAULT_RELAY))
        return cls(
            relay=relay,
            direct=_bool(env, "JARVIS_DIRECT", not relay),
            public_hostnames=hostnames,
            gemini_text_model=_model(env, "GEMINI_TEXT_MODEL", DEFAULT_TEXT_MODEL),
            gemini_transcribe_model=_model(
                env, "GEMINI_TRANSCRIBE_MODEL", _model(env, "GEMINI_TEXT_MODEL", DEFAULT_TEXT_MODEL)
            ),
            gemini_fallback_models=_models(env, "GEMINI_FALLBACK_MODELS", DEFAULT_FALLBACK_MODELS),
            openrouter_models=_free_models(env, "OPENROUTER_MODELS"),
            claude_model=_model(env, "CLAUDE_MODEL", DEFAULT_CLAUDE_MODEL),
            openai_model=_model(env, "OPENAI_MODEL", DEFAULT_OPENAI_MODEL),
            grok_model=_model(env, "GROK_MODEL", DEFAULT_GROK_MODEL),
            other_ai=_other_ai(env),
            local_ai=_local_ai(env),
            planner_send_screenshot=_bool(env, "JARVIS_PLANNER_SEND_SCREENSHOT", True),
            max_task_steps=_int(env, "JARVIS_MAX_TASK_STEPS", 25, 1, 100),
            approval_timeout_s=_int(env, "JARVIS_APPROVAL_TIMEOUT_S", 120, 15, 900),
            ai_click_approval=click_mode,
            full_access=_bool(env, "JARVIS_FULL_ACCESS", False),
            handed_to=env.get("JARVIS_HANDED_TO", "").strip(),
            ai_url_allowlist=url_hosts,
            island=_bool(env, "JARVIS_ISLAND", True),
            pc_voice=_bool(env, "JARVIS_PC_VOICE", True),
            speak=_bool(env, "JARVIS_SPEAK", True),
            auto_update=_bool(env, "JARVIS_AUTO_UPDATE", True),
            language=_language(env),
            bind_host=validate_bind_host(env.get("JARVIS_BIND_HOST", "127.0.0.1")),
            port=_int(env, "JARVIS_PORT", 8765, 1024, 65535),
            log_level=level,
            data_dir=data_dir,
            apps_file=apps_file,
            dev_mode=_bool(env, "JARVIS_DEV_MODE", False),
            audit_verbose=_bool(env, "JARVIS_AUDIT_VERBOSE", False),
            screenshot_max_width=_int(env, "JARVIS_SCREENSHOT_MAX_WIDTH", 1280, 320, 7680),
            tool_timeout_s=_int(env, "JARVIS_TOOL_TIMEOUT_S", 30, 1, 120),
        )
