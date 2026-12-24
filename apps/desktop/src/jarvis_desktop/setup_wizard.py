"""First-run setup for people who double-click jarvis-desktop.exe.

Asks for a free AI key (stored in Windows Credential Manager), finds this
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
from pathlib import Path, PureWindowsPath

from jarvis_desktop.config import (
    ConfigError,
    Settings,
    validate_public_hostname,
    write_setting,
)

Ask = Callable[[str], str]


def parse_tailscale_name(status_json: str) -> str | None:
    """This machine's MagicDNS name from ``tailscale status --json``, if Tailscale is on.

    The name stays filled in while Tailscale is switched off ("Stopped") or the
    sign-in expired ("NeedsLogin"), so the backend state must be "Running".
    """
    try:
        data = json.loads(status_json)
        if data.get("BackendState", "Running") != "Running":
            return None
        name = str(data["Self"]["DNSName"]).rstrip(".")
        return validate_public_hostname(name) if name.endswith(".ts.net") else None
    except (ValueError, KeyError, TypeError, ConfigError):
        return None


def _env_get(env: dict[str, str], name: str) -> str | None:
    # Windows env names are case-insensitive, but a plain dict copy of
    # os.environ holds them upper-cased ("PROGRAMFILES"), so match either way.
    want = name.upper()
    for key, value in env.items():
        if key.upper() == want and value:
            return value
    return None


def _service_dir() -> Path | None:  # pragma: no cover - Windows only
    """Folder of the installed Tailscale service (tailscaled.exe), from the registry."""
    if sys.platform != "win32":
        return None
    import winreg

    try:
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Services\Tailscale"
        ) as key:
            image, _ = winreg.QueryValueEx(key, "ImagePath")
    except OSError:
        return None
    return tailscale_dir_from_image_path(str(image))


def tailscale_dir_from_image_path(image: str) -> Path | None:
    """``"C:\\Program Files\\Tailscale\\tailscaled.exe" args`` -> its folder."""
    image = image.strip()
    if image.startswith('"'):
        exe = image[1:].split('"', 1)[0]
    else:
        lower = image.lower()
        idx = lower.find(".exe")
        exe = image[: idx + 4] if idx >= 0 else image
    if not exe.lower().endswith("tailscaled.exe"):
        return None
    return Path(str(PureWindowsPath(exe).parent))


def tailscale_candidates(env: dict[str, str]) -> list[Path]:
    dirs: list[Path] = []
    for var in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)", "LOCALAPPDATA"):
        base = _env_get(env, var)
        if base:
            dirs.append(Path(base) / "Tailscale")
    drive = _env_get(env, "SystemDrive") or "C:"
    dirs.append(Path(drive + "\\") / "Program Files" / "Tailscale")
    out: list[Path] = []
    for d in dirs:
        exe = d / "tailscale.exe"
        if exe not in out:
            out.append(exe)
    return out


def find_tailscale(env: dict[str, str] | None = None) -> Path | None:
    env = dict(os.environ) if env is None else env
    # PATH first, but it is stale if Tailscale was installed after JARVIS started.
    found = shutil.which("tailscale", path=_env_get(env, "PATH"))
    if found:
        return Path(found)
    candidates = tailscale_candidates(env)
    service = _service_dir()
    if service is not None:
        candidates.insert(0, service / "tailscale.exe")
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def _run(
    argv: list[str], env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str] | None:
    try:
        # Fixed argv, no shell: the Tailscale CLI, or the fixed signature check.
        return subprocess.run(  # noqa: S603
            argv,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
            env=env,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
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


def serve_forwards_to(serve_json: str, port: int) -> bool:
    """True if ``tailscale serve status --json`` proxies HTTPS to JARVIS's loopback port.

    ``{}`` means Serve is off. A working setup looks like
    ``{"Web": {"pc.tail1.ts.net:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:8765"}}}}}``.
    """
    try:
        data = json.loads(serve_json or "{}")
    except ValueError:
        return False
    if not isinstance(data, dict):
        return False
    web = data.get("Web") or {}
    if not isinstance(web, dict):
        return False
    wanted = {f"http://127.0.0.1:{port}", f"http://localhost:{port}", f"127.0.0.1:{port}"}
    for host_port, cfg in web.items():
        if not str(host_port).endswith(":443") or not isinstance(cfg, dict):
            continue
        handlers = cfg.get("Handlers") or {}
        root = handlers.get("/") if isinstance(handlers, dict) else None
        if isinstance(root, dict) and str(root.get("Proxy", "")).rstrip("/") in wanted:
            return True
    return False


def serve_is_on(exe: Path, port: int) -> bool:
    result = _run([str(exe), "serve", "status", "--json"])
    if result is None or result.returncode != 0:
        return False
    return serve_forwards_to(result.stdout, port)


def _yes(answer: str) -> bool:
    return answer.strip().lower() in {"y", "yes", "ha", "haan", "হ্যাঁ"}


def run_setup(settings: Settings, ask: Ask = input, *, force: bool = False) -> Settings:
    """Interactive setup. Returns settings re-read after any change."""
    from jarvis_desktop.controller import KEY_NOT_USABLE
    from jarvis_desktop.key_help import KEY_HELP
    from jarvis_desktop.security.secrets import detect_service, get_api_keys, store_api_key

    print("\n=== JARVIS setup ===")
    if force or (settings.local_ai is None and not get_api_keys()):
        import getpass

        print("JARVIS needs a free AI key from one of these. You can add the other one later.")
        for help_ in KEY_HELP.values():
            print(f"\n{help_.title}: {help_.summary}")
            for label, url in help_.links:
                print(f"  {label}: {url}")
            print(f"  {help_.note}")
        key = getpass.getpass("\nPaste the key (hidden, Enter to skip): ").strip()
        ai = detect_service(key)
        if key and ai is None:
            print(KEY_NOT_USABLE, file=sys.stderr)
        elif key and ai:
            try:
                store_api_key(key, ai)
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
