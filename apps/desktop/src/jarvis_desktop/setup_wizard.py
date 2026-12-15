"""First-run setup for people who double-click jarvis-desktop.exe.

Asks for the Gemini key (stored in Windows Credential Manager), finds this
PC's Tailscale name and remembers it in <data dir>/settings.env, and offers to
turn on Tailscale Serve. Everything is optional and can be re-run with
``jarvis-desktop setup``.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from jarvis_desktop.config import (
    ConfigError,
    Settings,
    validate_public_hostname,
    write_setting,
)

Ask = Callable[[str], str]


def parse_tailscale_name(status_json: str) -> str | None:
    """Return this machine's MagicDNS name from ``tailscale status --json``."""
    try:
        data = json.loads(status_json)
        name = str(data["Self"]["DNSName"]).rstrip(".")
        return validate_public_hostname(name) if name.endswith(".ts.net") else None
    except (ValueError, KeyError, TypeError, ConfigError):
        return None


def find_tailscale(env: dict[str, str] | None = None) -> Path | None:
    env = dict(os.environ) if env is None else env
    found = shutil.which("tailscale")
    if found:
        return Path(found)
    for var in ("ProgramFiles", "ProgramFiles(x86)"):
        base = env.get(var)
        if base:
            candidate = Path(base) / "Tailscale" / "tailscale.exe"
            if candidate.is_file():
                return candidate
    return None


def _run(argv: list[str]) -> subprocess.CompletedProcess[str] | None:
    try:
        # Fixed argv, no shell. Only ever runs the Tailscale CLI.
        return subprocess.run(  # noqa: S603
            argv, capture_output=True, text=True, timeout=15, check=False
        )
    except subprocess.TimeoutExpired as e:
        # e.g. Serve waits for you to enable it in the admin console and prints
        # the link to do so: keep that output so we can show it.
        def text(v: object) -> str:
            return v.decode(errors="replace") if isinstance(v, bytes) else str(v or "")

        return subprocess.CompletedProcess(argv, -1, text(e.stdout), text(e.stderr))
    except OSError:
        return None


def detect_tailscale_name(exe: Path) -> str | None:
    result = _run([str(exe), "status", "--json"])
    if result is None or result.returncode != 0:
        return None
    return parse_tailscale_name(result.stdout)


def _yes(answer: str) -> bool:
    return answer.strip().lower() in {"y", "yes", "ha", "haan", "হ্যাঁ"}


def run_setup(settings: Settings, ask: Ask = input, *, force: bool = False) -> Settings:
    """Interactive setup. Returns settings re-read after any change."""
    from jarvis_desktop.security.secrets import get_api_key, store_api_key

    print("\n=== JARVIS setup ===")
    if force or not get_api_key():
        import getpass

        print("Paste your Gemini API key from https://aistudio.google.com/app/apikey")
        key = getpass.getpass("Gemini API key (hidden, Enter to skip): ").strip()
        if key:
            try:
                store_api_key(key)
                print("Key saved in Windows Credential Manager.")
            except Exception as e:  # keyring backend missing, etc.
                print(f"Could not save the key ({type(e).__name__}).", file=sys.stderr)
        else:
            print("Skipped. Voice and AI tasks stay off until you add a key.")

    if force or not settings.public_hostnames:
        exe = find_tailscale()
        if exe is None:
            print(
                "Tailscale is not installed. Install it from https://tailscale.com/download "
                "on this PC and your phone, sign in to the same account, then run setup again."
            )
        else:
            name = detect_tailscale_name(exe)
            if name is None:
                print("Tailscale is installed but not signed in / MagicDNS is off.")
            else:
                write_setting(settings.data_dir, "JARVIS_PUBLIC_HOSTNAMES", name)
                print(f"Your phone will connect to: https://{name}")
                prompt = (
                    f"Turn on Tailscale Serve (private to your tailnet) for port "
                    f"{settings.port} now? [y/N]: "
                )
                if _yes(ask(prompt)):
                    r = _run([str(exe), "serve", "--bg", f"http://127.0.0.1:{settings.port}"])
                    ok = r is not None and r.returncode == 0
                    print("Tailscale Serve is on." if ok else "Tailscale Serve is not on yet:")
                    if r is not None and not ok:
                        # Tailscale's own message (often a link to enable Serve).
                        print(((r.stdout or "") + (r.stderr or "")).strip()[:800])
                        print("Do what it says, then run Setup.bat again.")
    print("Setup done. Next: start JARVIS, then pair your phone.\n")
    return Settings.from_env()
