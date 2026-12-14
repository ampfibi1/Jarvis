"""Command-line entry point: ``jarvis-desktop serve`` and local client commands."""

from __future__ import annotations

import argparse
import base64
import contextlib
import json
import logging
import sys
import threading
from pathlib import Path
from typing import Any

from jarvis_desktop.config import ConfigError, Settings
from jarvis_desktop.logging_setup import REDACTOR, configure_logging

log = logging.getLogger("jarvis_desktop")


def build_adapter(use_fake: bool, abort: threading.Event) -> Any:
    if use_fake:
        from jarvis_desktop.tools.fake import FakeDesktopAdapter

        adapter = FakeDesktopAdapter(abort=abort)
        adapter.add_window("notepad.exe", "Untitled - Notepad (fake)")
        adapter.foreground = adapter.windows[0].hwnd
        return adapter
    if sys.platform != "win32":
        raise ConfigError("The real desktop adapter needs Windows. Use 'serve --fake' elsewhere.")
    from jarvis_desktop.tools.win32 import Win32DesktopAdapter

    return Win32DesktopAdapter(abort=abort)


def serve(settings: Settings, use_fake: bool) -> int:
    import uvicorn

    from jarvis_desktop.api.app import AgentState, create_app
    from jarvis_desktop.orchestration.executor import Executor
    from jarvis_desktop.orchestration.killswitch import KillSwitch
    from jarvis_desktop.security.apps import AppResolver, load_apps
    from jarvis_desktop.security.auth import generate_token, remove_token_file, write_token_file
    from jarvis_desktop.storage.audit import AuditLog
    from jarvis_desktop.tools.registry import ToolContext

    if sys.platform == "win32" and not use_fake:
        from jarvis_desktop.tools import win32

        # Must run before any screen/window call so coordinates are physical pixels.
        log.info("dpi awareness", extra={"fields": {"mode": win32.set_dpi_awareness()}})
        if win32.is_process_elevated():
            log.error("refusing to run as Administrator; start JARVIS from a normal shell")
            return 2

    kill = KillSwitch()
    adapter = build_adapter(use_fake, kill.event)
    apps = AppResolver(load_apps(settings.apps_file))
    audit = AuditLog(settings.audit_path, verbose=settings.audit_verbose)
    ctx = ToolContext(adapter, apps, kill, screenshot_max_width=settings.screenshot_max_width)
    executor = Executor(ctx, audit, timeout_s=settings.tool_timeout_s)

    token = generate_token()
    REDACTOR.add_secret(token)
    token_path = write_token_file(settings.data_dir, token)
    state = AgentState(token=token, port=settings.port, executor=executor)
    app = create_app(state, dev_mode=settings.dev_mode)

    config = uvicorn.Config(
        app,
        host=settings.bind_host,  # validated loopback literal
        port=settings.port,
        log_config=None,
        access_log=False,
        server_header=False,
        date_header=False,
    )
    server = uvicorn.Server(config)
    audit.write("agent_start", adapter=adapter.name, host=settings.bind_host, port=settings.port)
    log.info(
        "JARVIS agent listening",
        extra={
            "fields": {
                "url": f"http://{settings.bind_host}:{settings.port}",
                "token_file": str(token_path),
                "adapter": adapter.name,
            }
        },
    )
    try:
        # uvicorn re-raises the captured Ctrl+C after its own shutdown.
        with contextlib.suppress(KeyboardInterrupt):
            server.run()
    finally:
        # Safe shutdown: stop new actions, release any held input, revoke token.
        executor.trip("shutdown")
        remove_token_file(settings.data_dir)
        audit.write("agent_stop")
        audit.close()
        log.info("JARVIS agent stopped")
    return 0


def _print(status: int, body: Any) -> int:
    print(json.dumps(body, indent=2, ensure_ascii=False))
    return 0 if 200 <= status < 300 else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="jarvis-desktop")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_serve = sub.add_parser("serve", help="run the local agent")
    p_serve.add_argument("--fake", action="store_true", help="use the in-memory fake desktop")
    sub.add_parser("status")
    sub.add_parser("tools")
    sub.add_parser("stop", help="emergency stop (latched until resume)")
    sub.add_parser("resume")
    p_inv = sub.add_parser("invoke", help="invoke one tool")
    p_inv.add_argument("tool")
    p_inv.add_argument("--args", default="{}", help="JSON object of tool arguments")
    p_shot = sub.add_parser("screenshot", help="capture and save a PNG you choose")
    p_shot.add_argument("--out", required=True, type=Path)
    p_shot.add_argument("--monitor", type=int, default=0)
    ns = parser.parse_args(argv)

    try:
        settings = Settings.from_env()
    except ConfigError as e:
        print(f"config error: {e}", file=sys.stderr)
        return 2
    configure_logging(settings.log_level)

    if ns.cmd == "serve":
        try:
            return serve(settings, ns.fake)
        except ConfigError as e:
            print(f"config error: {e}", file=sys.stderr)
            return 2

    from jarvis_desktop.client import AgentClient

    try:
        client = AgentClient(settings)
    except FileNotFoundError:
        print("agent is not running (no session token file)", file=sys.stderr)
        return 2
    if ns.cmd == "status":
        return _print(*client.status())
    if ns.cmd == "tools":
        return _print(*client.tools())
    if ns.cmd == "stop":
        return _print(*client.stop())
    if ns.cmd == "resume":
        return _print(*client.resume())
    if ns.cmd == "invoke":
        try:
            args = json.loads(ns.args)
        except ValueError:
            print("--args must be a JSON object", file=sys.stderr)
            return 2
        return _print(*client.invoke(ns.tool, args))
    if ns.cmd == "screenshot":
        status, body = client.invoke("capture_screenshot", {"monitor": ns.monitor})
        if status != 200:
            return _print(status, body)
        result = body["payload"]["result"]
        ns.out.write_bytes(base64.b64decode(result.pop("image_base64")))
        return _print(status, {"saved": str(ns.out), **result})
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
