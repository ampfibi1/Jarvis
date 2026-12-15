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


def build_provider(settings: Settings, api_key: str | None) -> Any:
    if not api_key:
        return None
    from jarvis_desktop.ai.gemini import GeminiProvider

    REDACTOR.add_secret(api_key)
    return GeminiProvider(api_key, settings.gemini_text_model, settings.gemini_transcribe_model)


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

    from jarvis_desktop.security.secrets import get_api_key
    from jarvis_desktop.storage.database import Database

    provider = build_provider(settings, get_api_key())
    db = Database(settings.db_path)
    token = generate_token()
    REDACTOR.add_secret(token)
    token_path = write_token_file(settings.data_dir, token)
    state = AgentState(
        token=token,
        port=settings.port,
        executor=executor,
        db=db,
        provider_factory=lambda: provider,
        public_hostnames=settings.public_hostnames,
        max_task_steps=settings.max_task_steps,
        send_screenshot=settings.planner_send_screenshot,
        click_approval=settings.ai_click_approval,
        ai_url_allowlist=settings.ai_url_allowlist,
        approval_timeout_s=settings.approval_timeout_s,
    )
    if provider is None:
        log.warning(
            "Gemini is not configured: voice and AI tasks are disabled. "
            "Set GEMINI_API_KEY or run 'jarvis-desktop set-api-key'."
        )
    else:
        log.info(
            "Gemini planner configured",
            extra={
                "fields": {
                    "model": settings.gemini_text_model,
                    "screenshots_to_model": settings.planner_send_screenshot,
                }
            },
        )
        if settings.planner_send_screenshot:
            log.warning(
                "AI tasks send screenshots of your screen to Google Gemini. On the free "
                "tier Google may use this content to improve its products."
            )
    if settings.public_hostnames:
        log.info(
            "remote access names accepted",
            extra={"fields": {"hostnames": list(settings.public_hostnames)}},
        )
    app = create_app(state, dev_mode=settings.dev_mode)

    config = uvicorn.Config(
        app,
        host=settings.bind_host,  # validated loopback literal
        port=settings.port,
        log_config=None,
        access_log=False,
        server_header=False,
        date_header=False,
        ws_max_size=64 * 1024,  # reject oversized WebSocket frames at the protocol layer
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
    hotkey = None
    if sys.platform == "win32" and not use_fake:
        hotkey = win32.StopHotkey(lambda: state.stop_from_thread("hotkey"))
        if hotkey.start():
            log.info(
                "global emergency stop hotkey active",
                extra={"fields": {"hotkey": win32.STOP_HOTKEY_LABEL}},
            )
        else:
            log.warning(
                "could not register the global stop hotkey (another app uses it); "
                "use the phone STOP button or 'jarvis-desktop stop'"
            )
    try:
        # uvicorn re-raises the captured Ctrl+C after its own shutdown.
        with contextlib.suppress(KeyboardInterrupt):
            server.run()
    finally:
        # Safe shutdown: stop new actions, release any held input, revoke token.
        executor.trip("shutdown")
        if hotkey is not None:
            hotkey.close()
        remove_token_file(settings.data_dir)
        audit.write("agent_stop")
        audit.close()
        db.close()
        log.info("JARVIS agent stopped")
    return 0


def _print(status: int, body: Any) -> int:
    print(json.dumps(body, indent=2, ensure_ascii=False))
    return 0 if 200 <= status < 300 else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="jarvis-desktop",
        description="With no command (e.g. double-clicked): first-run setup, then serve.",
    )
    sub = parser.add_subparsers(dest="cmd")
    sub.add_parser("setup", help="Gemini key, Tailscale name, Tailscale Serve (interactive)")
    p_serve = sub.add_parser("serve", help="run the local agent")
    p_serve.add_argument("--fake", action="store_true", help="use the in-memory fake desktop")
    sub.add_parser("status")
    sub.add_parser("tools")
    sub.add_parser("stop", help="emergency stop (latched until resume)")
    sub.add_parser("resume")
    p_inv = sub.add_parser("invoke", help="invoke one tool")
    p_inv.add_argument("tool")
    p_inv.add_argument("--args", default="{}", help="JSON object of tool arguments")
    sub.add_parser("pair", help="show a one-time code to pair your phone")
    p_dev = sub.add_parser("devices", help="list or revoke paired phones")
    p_dev.add_argument("action", choices=["list", "revoke"], nargs="?", default="list")
    p_dev.add_argument("device_id", nargs="?")
    p_task = sub.add_parser("task", help="give JARVIS an instruction (uses Gemini)")
    p_task.add_argument("instruction")
    sub.add_parser("tasks", help="recent task history")
    sub.add_parser("approvals", help="list pending approvals")
    p_appr = sub.add_parser("approve", help="approve a pending step")
    p_appr.add_argument("approval_id")
    p_rej = sub.add_parser("reject", help="reject a pending step")
    p_rej.add_argument("approval_id")
    p_ans = sub.add_parser("answer", help="answer a task's question")
    p_ans.add_argument("task_id")
    p_ans.add_argument("text")
    p_cancel = sub.add_parser("cancel", help="cancel a task")
    p_cancel.add_argument("task_id")
    sub.add_parser("set-api-key", help="store the Gemini API key in Windows Credential Manager")
    sub.add_parser("check-gemini", help="verify the API key and configured model ids")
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

    if ns.cmd in (None, "setup"):
        from jarvis_desktop.security.secrets import get_api_key
        from jarvis_desktop.setup_wizard import run_setup

        try:
            if ns.cmd == "setup" or not get_api_key() or not settings.public_hostnames:
                settings = run_setup(settings, force=ns.cmd == "setup")
        except ConfigError as e:
            print(f"config error: {e}", file=sys.stderr)
            return 2
        except (EOFError, KeyboardInterrupt):
            print("\nsetup cancelled", file=sys.stderr)
            return 1
        if ns.cmd == "setup":
            return 0

    if ns.cmd in (None, "serve"):
        try:
            return serve(settings, getattr(ns, "fake", False))
        except ConfigError as e:
            print(f"config error: {e}", file=sys.stderr)
            return 2

    if ns.cmd == "set-api-key":
        return _set_api_key()
    if ns.cmd == "check-gemini":
        return _check_gemini(settings)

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
    if ns.cmd == "pair":
        status, body = client.request("POST", "/v1/pairing/start")
        if status != 200:
            return _print(status, body)
        print(f"Pairing code: {body['code']}  (valid {body['expires_in_s']} s, single use)")
        if settings.public_hostnames:
            print(f"PC address for the phone: https://{settings.public_hostnames[0]}")
        else:
            print("No Tailscale name yet: run 'jarvis-desktop setup' (see INSTALL.md)")
        return 0
    if ns.cmd == "devices":
        if ns.action == "revoke":
            if not ns.device_id:
                print("usage: jarvis-desktop devices revoke <device_id>", file=sys.stderr)
                return 2
            return _print(*client.request("POST", f"/v1/devices/{ns.device_id}/revoke"))
        return _print(*client.request("GET", "/v1/devices"))
    if ns.cmd == "tasks":
        return _print(*client.request("GET", "/v1/tasks"))
    if ns.cmd == "approvals":
        return _print(*client.request("GET", "/v1/approvals"))
    if ns.cmd in ("approve", "reject"):
        return _respond_approval(client, ns.approval_id, ns.cmd)
    if ns.cmd == "answer":
        return _print(*client.command("task.answer", {"task_id": ns.task_id, "answer": ns.text}))
    if ns.cmd == "cancel":
        return _print(*client.command("task.cancel", {"task_id": ns.task_id}))
    if ns.cmd == "task":
        return _run_task(client, ns.instruction)
    if ns.cmd == "screenshot":
        status, body = client.invoke("capture_screenshot", {"monitor": ns.monitor})
        if status != 200:
            return _print(status, body)
        result = body["payload"]["result"]
        ns.out.write_bytes(base64.b64decode(result.pop("image_base64")))
        return _print(status, {"saved": str(ns.out), **result})
    return 2


def _set_api_key() -> int:
    import getpass

    from jarvis_desktop.security.secrets import store_api_key

    key = getpass.getpass("Gemini API key (input hidden): ").strip()
    if not key:
        print("no key entered", file=sys.stderr)
        return 2
    try:
        store_api_key(key)
    except Exception as e:
        print(f"could not store the key: {type(e).__name__}", file=sys.stderr)
        return 1
    print("Stored in the OS credential store. Restart the agent to use it.")
    return 0


def _check_gemini(settings: Settings) -> int:
    import asyncio

    from jarvis_desktop.security.secrets import get_api_key

    provider = build_provider(settings, get_api_key())
    if provider is None:
        print("No Gemini API key found (GEMINI_API_KEY or 'set-api-key').", file=sys.stderr)
        return 2
    result = asyncio.run(provider.check())
    print(json.dumps(result, indent=2))
    return 0 if all(v.get("ok") for v in result.values()) else 1


def _respond_approval(client: Any, approval_id: str, verb: str) -> int:
    status, body = client.request("GET", "/v1/approvals")
    if status != 200:
        return _print(status, body)
    match = next((a for a in body["approvals"] if a["approval_id"] == approval_id), None)
    if match is None:
        print("no pending approval with that id", file=sys.stderr)
        return 1
    return _print(
        *client.command(
            "approval.respond",
            {
                "approval_id": approval_id,
                "decision": "approve" if verb == "approve" else "reject",
                "step_hash": match["step_hash"],
            },
        )
    )


def _run_task(client: Any, instruction: str) -> int:
    import time

    status, body = client.command("task.submit", {"instruction": instruction, "source": "text"})
    if status != 200:
        return _print(status, body)
    task_id = body["payload"]["task"]["task_id"]
    print(f"task {task_id} started (Ctrl+C stops following; use 'cancel' to cancel)")
    seen_steps: dict[str, str] = {}
    last_state = None
    try:
        while True:
            time.sleep(1)
            status, body = client.request("GET", "/v1/status")
            task = (body.get("payload") or {}).get("active_task") or {}
            if task.get("task_id") != task_id:
                break
            for step in task.get("steps", []):
                if seen_steps.get(step["step_id"]) != step["state"]:
                    seen_steps[step["step_id"]] = step["state"]
                    print(f"  [{step['state']}] {step['description']}")
            if task.get("state") != last_state:
                last_state = task.get("state")
                print(f"state: {last_state}  {task.get('message') or ''}")
                for a in (body.get("payload") or {}).get("pending_approvals", []):
                    print(
                        f"  APPROVAL NEEDED: {a['description']}\n"
                        f"    jarvis-desktop approve {a['approval_id']}   (or reject)"
                    )
                if task.get("state") == "needs_user_input":
                    print(f"  QUESTION: {task.get('question')}")
            if last_state in ("completed", "failed", "cancelled"):
                return 0 if last_state == "completed" else 1
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
