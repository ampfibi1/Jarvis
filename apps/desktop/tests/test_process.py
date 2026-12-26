"""Mocked integration, real process: run ``jarvis-desktop serve --fake`` and talk
to it over real loopback HTTP using the CLI. No real desktop input occurs."""

from __future__ import annotations

import json
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="POSIX signal handling used")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _non_loopback_ip() -> str | None:
    """Address of the default-route interface (a UDP connect sends no packets)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))  # TEST-NET-1, never routed
        except OSError:
            return None
        ip = str(s.getsockname()[0])
    return None if ip.startswith("127.") else ip


def _env(tmp_path: Path, port: int, **extra: str) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("JARVIS_")}
    env.update(
        {
            "JARVIS_DATA_DIR": str(tmp_path),
            "JARVIS_PORT": str(port),
            "JARVIS_DIRECT": "false",
            **extra,
        }
    )
    return env


def _cli(env: dict[str, str], *args: str) -> tuple[int, dict]:
    p = subprocess.run(
        [sys.executable, "-m", "jarvis_desktop.main", *args],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    return p.returncode, json.loads(p.stdout) if p.stdout.strip() else {}


def test_serve_refuses_unsafe_startups(tmp_path: Path) -> None:
    port = _free_port()
    bad_bind = subprocess.run(
        [sys.executable, "-m", "jarvis_desktop.main", "serve", "--fake"],
        env=_env(tmp_path, port, JARVIS_BIND_HOST="0.0.0.0"),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert bad_bind.returncode == 2 and "loopback" in bad_bind.stderr
    if sys.platform == "darwin":
        return  # a Mac always has a desktop
    no_fake = subprocess.run(
        [sys.executable, "-m", "jarvis_desktop.main", "serve"],
        env={**_env(tmp_path, port), "DISPLAY": "", "WAYLAND_DISPLAY": ""},
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert no_fake.returncode == 2 and "no desktop here" in no_fake.stderr


def test_serve_end_to_end_with_fake_desktop(tmp_path: Path) -> None:
    port = _free_port()
    env = _env(tmp_path, port)
    proc = subprocess.Popen(
        [sys.executable, "-m", "jarvis_desktop.main", "serve", "--fake"],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    token_file = tmp_path / "session.token"
    try:
        deadline = time.monotonic() + 15
        while True:
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                    break
            except OSError:
                if time.monotonic() > deadline or proc.poll() is not None:
                    pytest.fail(
                        "agent did not start: " + (proc.stderr.read() if proc.stderr else "")
                    )
                time.sleep(0.1)
        while not token_file.exists():  # written after the port is taken, on purpose
            assert time.monotonic() < deadline and proc.poll() is None, "no token file"
            time.sleep(0.05)
        token = token_file.read_text()

        # Not reachable on a non-loopback address of this host.
        external_ip = _non_loopback_ip()
        assert external_ip is not None, "no non-loopback interface to test against"
        with pytest.raises(OSError), socket.create_connection((external_ip, port), timeout=0.5):
            pass

        rc, body = _cli(env, "status")
        assert rc == 0 and body["payload"]["state"] == "ready"
        rc, body = _cli(
            env, "invoke", "keyboard_type", "--args", json.dumps({"text": "আমি বাংলা লিখছি"})
        )
        assert rc == 0 and body["payload"]["result"]["typed_chars"] == 15
        rc, body = _cli(env, "invoke", "run_shell", "--args", "{}")
        assert rc == 1 and body["payload"]["code"] == "UNKNOWN_TOOL"
        rc, body = _cli(env, "screenshot", "--out", str(tmp_path / "shot.png"))
        assert rc == 0 and (tmp_path / "shot.png").read_bytes().startswith(b"\x89PNG")
        _pair_and_use_websocket(port, token)

        rc, body = _cli(env, "stop")
        assert rc == 0 and body["payload"]["state"] == "stopped"
        rc, body = _cli(env, "invoke", "get_active_window")
        assert body["payload"]["code"] == "AGENT_STOPPED"
        rc, body = _cli(env, "resume")
        assert body["payload"]["state"] == "ready"
    finally:
        proc.send_signal(signal.SIGINT)
        try:
            _, stderr = proc.communicate(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
            raise
    assert proc.returncode == 0
    assert not token_file.exists(), "token must be removed on clean shutdown"
    assert token not in stderr, "token must never be logged"
    audit = (tmp_path / "logs" / "audit.jsonl").read_text(encoding="utf-8")
    assert "আমি" not in audit and token not in audit
    events = [json.loads(line)["event"] for line in audit.splitlines()]
    assert events[0] == "agent_start" and events[-1] == "agent_stop"
    assert "emergency_stop" in events


def _pair_and_use_websocket(port: int, token: str) -> None:
    """Pair a 'phone' over real HTTP and drive the real uvicorn WebSocket."""
    import urllib.request
    import uuid
    from datetime import UTC, datetime, timedelta

    from websockets.sync.client import connect

    base = f"http://127.0.0.1:{port}"

    def post(path: str, body: dict | None, auth: str | None) -> dict:
        req = urllib.request.Request(  # noqa: S310 - loopback test server
            base + path,
            data=json.dumps(body or {}).encode(),
            method="POST",
            headers={
                "Content-Type": "application/json",
                **({"Authorization": f"Bearer {auth}"} if auth else {}),
            },
        )
        with urllib.request.urlopen(req, timeout=10) as r:  # noqa: S310
            return json.loads(r.read())

    code = post("/v1/pairing/start", None, token)["code"]
    dev = post("/v1/pair", {"code": code, "device_name": "Test phone"}, None)
    cred = f"{dev['device_id']}.{dev['device_secret']}"
    now = datetime.now(UTC)
    with connect(
        f"ws://127.0.0.1:{port}/v1/ws",
        proxy=None,
        additional_headers={"Authorization": f"Bearer {cred}"},
        origin=f"http://127.0.0.1:{port}",
    ) as ws:  # type: ignore[arg-type]
        ws.send(json.dumps({"type": "hello", "last_seq": None, "boot_id": None}))
        hello = json.loads(ws.recv(timeout=5))
        assert hello["type"] == "hello_ok"
        env = {
            "protocol": 1,
            "request_id": str(uuid.uuid4()),
            "issued_at": now.isoformat(),
            "expires_at": (now + timedelta(seconds=30)).isoformat(),
            "type": "screen.capture",
            "payload": {"max_width": 640},
        }
        ws.send(json.dumps(env))
        while True:
            msg = json.loads(ws.recv(timeout=5))
            if msg.get("request_id") == env["request_id"]:
                break
        assert msg["type"] == "screenshot" and msg["payload"]["mime"] == "image/jpeg"
    # A wrong credential is refused at the handshake.
    with (
        pytest.raises(Exception),  # noqa: B017 - InvalidStatus or ConnectionClosed
        connect(
            f"ws://127.0.0.1:{port}/v1/ws",
            proxy=None,
            additional_headers={"Authorization": "Bearer 0123456789abcdef.bad"},
        ) as ws,
    ):
        ws.send(json.dumps({"type": "hello"}))
        ws.recv(timeout=5)
