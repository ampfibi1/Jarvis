"""Make the PC reachable from the phone over the internet, privately, via Tailscale.

Steps the JARVIS window walks through (each can be retried):

1. Tailscale installed?  If not, download the official installer from
   pkgs.tailscale.com over HTTPS, check its Authenticode signature is valid and
   issued to Tailscale, and start it (Windows shows its own admin prompt).
2. Signed in?  If not, start ``tailscale up`` and open the sign-in page.
3. Tailscale Serve on?  ``tailscale serve --bg http://127.0.0.1:<port>``: HTTPS
   for this PC's private name, reachable only from the user's own tailnet.
   JARVIS itself still listens on loopback only.

Nothing here runs anything chosen by the AI or the phone: the commands are fixed.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import webbrowser
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from jarvis_desktop.setup_wizard import (
    _run,
    detect_tailscale_name,
    find_tailscale,
    serve_is_on,
)

INSTALLER_URL = "https://pkgs.tailscale.com/stable/tailscale-setup-latest.exe"
TAILSCALE_SIGNER = "Tailscale Inc."  # O= of the signing certificate
PLAY_STORE_URL = "https://play.google.com/store/apps/details?id=com.tailscale.ipn"
_URL_RE = re.compile(r"https://[^\s\"'<>]+")

Report = Callable[[str], None]


@dataclass
class ConnectResult:
    ok: bool
    hostname: str | None = None
    message: str = ""
    link: str | None = None  # a page the user must open (sign-in, enable Serve)


def first_url(text: str) -> str | None:
    m = _URL_RE.search(text or "")
    return m.group(0).rstrip(".,)") if m else None


def signature_verdict(output: str, org: str = TAILSCALE_SIGNER) -> bool:
    """Read ``<status>\\n<signer subject>`` from :func:`read_signature`."""
    lines = [ln.strip() for ln in (output or "").splitlines() if ln.strip()]
    if len(lines) < 2 or lines[0] != "Valid":
        return False
    m = re.search(r'(?:^|,\s*)O="?([^",]+)', lines[1])
    return m is not None and m.group(1).strip() == org.strip()


def read_signature(path: Path) -> str:  # pragma: no cover - Windows only
    """Authenticode status and signer via PowerShell (no extra dependencies).

    The path goes in through an environment variable: ``powershell -Command``
    does not pass extra arguments as ``$args``, it pastes them into the command.
    """
    script = (
        "$s = Get-AuthenticodeSignature -LiteralPath $env:JARVIS_VERIFY_PATH; "
        "Write-Output ([string]$s.Status); "
        "Write-Output ([string]$s.SignerCertificate.Subject)"
    )
    env = dict(os.environ)
    # A PSModulePath inherited from PowerShell 7 stops Windows PowerShell 5.1
    # loading its own Security module, and then the check returns nothing.
    for key in [k for k in env if k.upper() == "PSMODULEPATH"]:
        del env[key]
    env["JARVIS_VERIFY_PATH"] = str(path)
    root = next((v for k, v in env.items() if k.upper() == "SYSTEMROOT"), r"C:\Windows")
    ps = Path(root) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    r = _run([str(ps), "-NoProfile", "-NonInteractive", "-Command", script], env=env)
    if r is None:
        return ""
    return (r.stdout or "") + ("\n" + r.stderr if r.stderr else "")


def signature_ok(path: Path, org: str = TAILSCALE_SIGNER) -> bool:  # pragma: no cover
    return signature_verdict(read_signature(path), org)


def install_tailscale(report: Report, wait_s: float = 900) -> bool:  # pragma: no cover
    """Download, verify and launch the official installer; wait until it is installed."""
    if sys.platform != "win32":
        report("Automatic install is only available on Windows.")
        return False
    report("Downloading Tailscale…")
    target = Path(tempfile.gettempdir()) / "tailscale-setup-latest.exe"
    try:
        with urllib.request.urlopen(INSTALLER_URL, timeout=120) as resp:
            target.write_bytes(resp.read())
    except OSError:
        report("Download failed. Check the internet connection and try again.")
        return False
    if not signature_ok(target):
        target.unlink(missing_ok=True)
        report("The download was not signed by Tailscale, so it was deleted.")
        return False
    report("Installing Tailscale: click Yes when Windows asks for permission.")
    import ctypes

    # ShellExecute so Windows can show the admin (UAC) prompt the installer needs.
    ctypes.windll.shell32.ShellExecuteW(None, "open", str(target), None, None, 1)
    deadline = time.monotonic() + wait_s
    while time.monotonic() < deadline:
        if find_tailscale() is not None:
            return True
        time.sleep(3)
    report("Tailscale was not installed. Click Connect to try again.")
    return False


def backend_state(status_json: str) -> str | None:
    """``BackendState`` from ``tailscale status --json`` (None if unreadable)."""
    try:
        state = json.loads(status_json).get("BackendState")
    except (ValueError, AttributeError):
        return None
    return str(state) if state else None


def wait_for_service(exe: Path, wait_s: float = 90) -> bool:  # pragma: no cover - Windows
    """Right after installing, the Tailscale service can take a while to start."""
    deadline = time.monotonic() + wait_s
    while time.monotonic() < deadline:
        r = _run([str(exe), "status", "--json"])
        if r is not None and backend_state(r.stdout or ""):
            return True
        time.sleep(2)
    return False


def _start_up(exe: Path) -> tuple[subprocess.Popen[str], list[str]] | None:
    try:
        proc = subprocess.Popen(  # noqa: S603 - fixed argv, no shell
            [str(exe), "up"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except OSError:
        return None
    lines: list[str] = []

    def _reader() -> None:
        if proc.stdout is not None:
            for line in proc.stdout:
                lines.append(line)

    threading.Thread(target=_reader, daemon=True).start()
    return proc, lines


def ensure_signed_in(exe: Path, report: Report, wait_s: float = 600) -> str | None:
    name = detect_tailscale_name(exe)
    if name:
        return name
    report("Starting Tailscale…")
    if not wait_for_service(exe):
        report("The Tailscale service is not running. Restart the PC, then press Connect.")
        return None
    name = detect_tailscale_name(exe)
    if name:
        return name
    report("Opening the Tailscale sign-in page. Sign in with Google (or any account).")
    started = _start_up(exe)
    if started is None:
        report("Could not start Tailscale.")
        return None
    proc, lines = started
    restarts = 0
    opened = False
    deadline = time.monotonic() + wait_s
    try:
        while time.monotonic() < deadline:
            if not opened:
                url = first_url("".join(lines))
                if url and "tailscale.com" in url:
                    webbrowser.open(url)
                    opened = True
            name = detect_tailscale_name(exe)
            if name:
                return name
            if proc.poll() is not None and not opened and restarts < 3:
                # "up" gave up early (e.g. the service was still starting): retry.
                restarts += 1
                time.sleep(2)
                again = _start_up(exe)
                if again is not None:
                    proc, lines = again
            time.sleep(2)
        return None
    finally:
        if proc.poll() is None:
            proc.terminate()


def tailscale_message(output: str, limit: int = 300) -> str:
    """Tailscale's own words, one line, trimmed, for showing in the window."""
    text = " ".join((output or "").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def enable_serve(exe: Path, port: int) -> ConnectResult:
    if serve_is_on(exe, port):
        return ConnectResult(True)
    r = _run([str(exe), "serve", "--bg", f"http://127.0.0.1:{port}"])
    out = "" if r is None else (r.stdout or "") + (r.stderr or "")
    # Trust what Tailscale reports afterwards, not only the exit code.
    if serve_is_on(exe, port):
        return ConnectResult(True)
    link = first_url(out)
    if link:
        return ConnectResult(
            False,
            message="Tailscale needs one more click: approve HTTPS on the page that opened, "
            "then press Connect again.",
            link=link,
        )
    if "access denied" in out.lower() or "permission" in out.lower():
        return ConnectResult(
            False,
            message="Tailscale refused the change from this Windows account. Open the "
            "Tailscale icon in the taskbar, make sure you are signed in on this PC, then "
            "press Connect again.",
        )
    detail = tailscale_message(out)
    return ConnectResult(
        False,
        message="Could not turn on Tailscale Serve."
        + (f" Tailscale said: {detail}" if detail else " Press Connect to try again."),
    )


@dataclass
class RemoteStatus:
    installed: bool
    hostname: str | None
    serving: bool


def remote_status(port: int) -> RemoteStatus:
    """Read-only check used by the window: can the phone reach this PC right now?"""
    exe = find_tailscale()
    if exe is None:
        return RemoteStatus(False, None, False)
    name = detect_tailscale_name(exe)
    return RemoteStatus(True, name, bool(name) and serve_is_on(exe, port))


def connect(port: int, report: Report) -> ConnectResult:
    last: list[str] = []

    def _report(text: str) -> None:
        last.append(text)
        report(text)

    exe = find_tailscale()
    if exe is None:
        if not install_tailscale(_report):
            # Keep the specific reason (download failed, bad signature, ...).
            reason = last[-1] if last else "Tailscale is not installed yet."
            return ConnectResult(False, message=reason)
        exe = find_tailscale()
        if exe is None:
            return ConnectResult(False, message="Tailscale is not installed yet.")
    last.clear()
    name = ensure_signed_in(exe, _report)
    if not name:
        reason = last[-1] if last and "sign-in page" not in last[-1] else ""
        return ConnectResult(False, message=reason or "Not signed in to Tailscale yet.")
    report("Turning on private HTTPS for this PC…")
    serve = enable_serve(exe, port)
    if not serve.ok:
        if serve.link:
            webbrowser.open(serve.link)
        return ConnectResult(False, hostname=name, message=serve.message, link=serve.link)
    return ConnectResult(True, hostname=name, message=f"Connected as {name}")
