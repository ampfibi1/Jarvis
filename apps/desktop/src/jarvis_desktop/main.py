"""Command-line entry point: ``jarvis-desktop serve`` and local client commands."""

from __future__ import annotations

import argparse
import base64
import io
import json
import logging
import sys
from pathlib import Path
from typing import Any
from urllib.parse import quote

from jarvis_desktop.config import ConfigError, Settings
from jarvis_desktop.logging_setup import configure_logging

log = logging.getLogger("jarvis_desktop")


def serve(settings: Settings, use_fake: bool) -> int:
    from jarvis_desktop.runtime import AdminRefusedError, PortTakenError, Runtime

    try:
        runtime = Runtime(settings, use_fake)
    except AdminRefusedError as e:
        log.error(str(e))
        return 2
    except PortTakenError:
        print(
            f"JARVIS is already running, or another program uses port {settings.port}",
            file=sys.stderr,
        )
        return 2
    runtime.run()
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
    sub.add_parser("setup", help="add an AI key (interactive)")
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
    p_task = sub.add_parser("task", help="give JARVIS an instruction (uses your AI key)")
    p_task.add_argument("instruction")
    sub.add_parser("tasks", help="recent task history")
    sub.add_parser("approvals", help="list pending approvals")
    p_mem = sub.add_parser("memories", help="list what JARVIS remembers, or forget one")
    p_mem.add_argument("action", nargs="?", choices=["list", "forget"], default="list")
    p_mem.add_argument("memory_id", nargs="?", type=int)
    p_appr = sub.add_parser("approve", help="approve a pending step")
    p_appr.add_argument("approval_id")
    p_rej = sub.add_parser("reject", help="reject a pending step")
    p_rej.add_argument("approval_id")
    p_ans = sub.add_parser("answer", help="answer a task's question")
    p_ans.add_argument("task_id")
    p_ans.add_argument("text")
    p_cancel = sub.add_parser("cancel", help="cancel a task")
    p_cancel.add_argument("task_id")
    p_rout = sub.add_parser("routines", help="list, run or delete saved routines")
    p_rout.add_argument("action", nargs="?", choices=["list", "run", "delete"], default="list")
    p_rout.add_argument("routine_id", nargs="?", type=int)
    p_save = sub.add_parser("save-routine", help="keep a finished task under a name")
    p_save.add_argument("task_id")
    p_save.add_argument("name")
    sub.add_parser("mcp", help="offer JARVIS as a tool to Claude Code, Cursor, Codex, ... (stdio)")
    sub.add_parser("set-api-key", help="store an AI key (Gemini, OpenRouter, Claude, OpenAI, Grok)")
    sub.add_parser(
        "check-ai", aliases=["check-gemini"], help="verify the AI keys and show the models used"
    )
    sub.add_parser("check-keyring", help="show which secret store the AI keys would use")
    sub.add_parser("doctor", help="check what works on this PC (sends nothing anywhere)")
    p_relay = sub.add_parser("relay", help="run your own relay for phones (needs HTTPS in front)")
    p_relay.add_argument("--host", default="127.0.0.1")
    p_relay.add_argument("--port", type=int, default=8780)
    p_shot = sub.add_parser("screenshot", help="capture and save a PNG you choose")
    p_shot.add_argument("--out", required=True, type=Path)
    p_shot.add_argument("--monitor", type=int, default=0)
    ns = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        # Into a pipe or file Windows would use a code page without most languages.
        if isinstance(stream, io.TextIOWrapper) and not stream.isatty():
            stream.reconfigure(encoding="utf-8")

    try:
        settings = Settings.from_env()
    except ConfigError as e:
        print(f"config error: {e}", file=sys.stderr)
        return 2
    configure_logging(settings.log_level)

    if ns.cmd in (None, "setup"):
        from jarvis_desktop.security.secrets import get_api_keys
        from jarvis_desktop.setup_wizard import run_setup

        try:
            has_ai = settings.local_ai is not None or bool(get_api_keys())
            if ns.cmd == "setup" or not has_ai:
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

    if ns.cmd == "relay":
        return _relay(ns.host, ns.port)
    if ns.cmd == "set-api-key":
        return _set_api_key()
    if ns.cmd in ("check-ai", "check-gemini"):
        return _check_ai(settings)
    if ns.cmd == "check-keyring":
        return _check_keyring()
    if ns.cmd == "doctor":
        return _doctor()

    if ns.cmd == "mcp":
        from jarvis_desktop.mcp import main as serve_mcp

        return serve_mcp(settings)

    from jarvis_desktop.client import AgentClient

    try:
        client = AgentClient(settings)
    except FileNotFoundError:
        print("JARVIS is not running (no session token file)", file=sys.stderr)
        return 2
    try:
        return _ask_agent(client, settings, ns)
    except TimeoutError:
        print("JARVIS did not answer in time", file=sys.stderr)
        return 2
    except OSError as e:
        print(f"JARVIS is not running ({e})", file=sys.stderr)
        return 2


def _ask_agent(client: Any, settings: Settings, ns: argparse.Namespace) -> int:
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
        return _show_pairing(settings, str(body["code"]))
    if ns.cmd == "devices":
        if ns.action == "revoke":
            if not ns.device_id:
                print("usage: jarvis-desktop devices revoke <device_id>", file=sys.stderr)
                return 2
            return _print(
                *client.request("POST", f"/v1/devices/{quote(ns.device_id, safe='')}/revoke")
            )
        return _print(*client.request("GET", "/v1/devices"))
    if ns.cmd == "tasks":
        return _print(*client.request("GET", "/v1/tasks"))
    if ns.cmd == "memories":
        if ns.action == "forget":
            if ns.memory_id is None:
                print("usage: jarvis-desktop memories forget <number>", file=sys.stderr)
                return 2
            return _print(*client.request("POST", f"/v1/memories/{ns.memory_id}/forget"))
        return _print(*client.request("GET", "/v1/memories"))
    if ns.cmd == "routines":
        if ns.action == "list":
            return _print(*client.request("GET", "/v1/routines"))
        if ns.routine_id is None:
            print(f"usage: jarvis-desktop routines {ns.action} <number>", file=sys.stderr)
            return 2
        return _print(*client.command(f"routine.{ns.action}", {"routine_id": ns.routine_id}))
    if ns.cmd == "save-routine":
        return _print(*client.command("routine.save", {"task_id": ns.task_id, "name": ns.name}))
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
        try:
            ns.out.write_bytes(base64.b64decode(result.pop("image_base64")))
        except OSError as e:
            print(f"could not save the picture: {e}", file=sys.stderr)
            return 1
        return _print(status, {"saved": str(ns.out), **result})
    return 2


def _show_pairing(settings: Settings, code: str) -> int:
    """The QR code in the terminal, for a PC without the JARVIS window."""
    import segno

    from jarvis_desktop.controller import pairing_link
    from jarvis_desktop.link.identity import load_identity
    from jarvis_desktop.link.service import LinkService
    from jarvis_desktop.runtime import direct_port

    link = LinkService(
        load_identity(settings.data_dir),
        settings.address,
        relay=settings.relay,
        direct_port=direct_port(settings),
    )
    link.direct_online = bool(link.direct_port)  # the running agent listens, not this command
    segno.make(pairing_link(link, code), error="l").terminal(compact=True)
    print("Scan it with JARVIS on your phone.")
    return 0


def _relay(host: str, port: int) -> int:
    import asyncio
    import contextlib

    from jarvis_desktop.link.relay import run

    print(f"relay on {host}:{port}. Put a web server with HTTPS in front of it.")
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(run(host, port))
    return 0


def _set_api_key() -> int:
    import getpass

    from jarvis_desktop.controller import KEY_NOT_USABLE
    from jarvis_desktop.security.secrets import clean_key, detect_service, store_api_key

    key = clean_key(
        getpass.getpass("API key of Gemini, OpenRouter, Claude, OpenAI or Grok (input hidden): ")
    )
    service = detect_service(key)
    if service is None:
        print(KEY_NOT_USABLE if key else "no key entered", file=sys.stderr)
        return 2
    try:
        store_api_key(key, service)
    except Exception as e:
        print(f"could not store the key: {type(e).__name__}", file=sys.stderr)
        return 1
    print("Stored in the OS credential store. Restart the agent to use it.")
    return 0


def _check_keyring() -> int:
    """Exit 0 when a real secret store is available (Credential Manager on Windows)."""
    try:
        import keyring
    except ImportError:
        print("keyring is not installed", file=sys.stderr)
        return 1
    backend = keyring.get_keyring()
    name = f"{type(backend).__module__}.{type(backend).__name__}"
    print(name)
    if sys.platform == "win32":
        return 0 if "Windows" in name else 1
    return 1 if "fail" in name.lower() else 0


def _doctor() -> int:
    """Try each feature of the system that JARVIS needs. Prints counts, never contents."""
    import threading

    from jarvis_desktop.runtime import build_adapter, build_provider
    from jarvis_desktop.security.apps import AppResolver, load_apps
    from jarvis_desktop.security.catalog import build_catalog
    from jarvis_desktop.security.secrets import AI_SERVICES, get_api_keys, service_name
    from jarvis_desktop.tools import package

    if sys.platform == "win32":
        from jarvis_desktop.tools import win32

        win32.set_dpi_awareness()
    try:
        adapter = build_adapter(False, threading.Event(), None)
    except ConfigError as e:
        print(f"FAILED  Desktop: {e}")
        return 1

    def screen() -> str:
        shot = adapter.capture(0, 640, "jpeg")
        return f"{shot.width}x{shot.height} picture"

    def controls() -> str:
        window = adapter.active_window()
        # Unlike ui_elements(), read() reports what went wrong.
        return f"{len(adapter.read_controls(window.hwnd))} controls" if window else "no window"

    def connections() -> str:
        """Every AI service can be loaded. Asks none of them."""
        s = Settings(other_ai=("https://api.example.com/v1", "x"))
        providers = build_provider(s, dict.fromkeys(AI_SERVICES, "x")).providers
        for p in providers:
            if hasattr(p, "connect"):
                p.connect()
        return ", ".join(p.name for p in providers)

    def listener() -> str:
        import vosk  # loads its library, which each system needs its own

        return f"{Path(vosk.__file__).parent.name}, short commands without the internet"

    checks: dict[str, Any] = {
        "Installed": lambda: (
            "from the Microsoft Store" if package.is_packaged() else "as a program"
        ),
        "Screen capture": screen,
        "Buttons by name": controls,
        "Start menu apps": lambda: f"{len(build_catalog(adapter.installed_apps()))} apps",
        "Built-in apps": lambda: ", ".join(AppResolver(load_apps(None)).installed_ids()),
        "Listener": listener,
        "AI connections": connections,
        "Own AI": lambda: (Settings.from_env().local_ai or ("", "not set"))[1],
        "AI key": lambda: ", ".join(map(service_name, get_api_keys())) or "not set",
    }
    failed = 0
    for name, check in checks.items():
        try:
            print(f"ok      {name}: {check()}")
        except Exception as e:
            failed += 1
            print(f"FAILED  {name}: {type(e).__name__}: {e}")
    return 1 if failed else 0


def _check_ai(settings: Settings) -> int:
    import asyncio

    from jarvis_desktop.runtime import build_provider
    from jarvis_desktop.security.secrets import get_api_keys

    provider = build_provider(settings, get_api_keys())
    if provider is None:
        print("No AI key found. Add one with 'jarvis-desktop set-api-key'.", file=sys.stderr)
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
    shown: set[str] = set()  # questions
    last_state = None
    try:
        while True:
            time.sleep(1)
            now = client.request("GET", "/v1/status")[1].get("payload") or {}
            task = now.get("active_task") or {}
            if task.get("task_id") != task_id:  # it ended, and another one came
                tasks = client.request("GET", "/v1/tasks")[1].get("tasks") or []
                task = next((t for t in tasks if t["task_id"] == task_id), None)
                if task is None:
                    return 1
            for step in task.get("steps", []):
                if seen_steps.get(step["step_id"]) != step["state"]:
                    seen_steps[step["step_id"]] = step["state"]
                    print(f"  [{step['state']}] {step['description']}")
            if task.get("state") != last_state:
                last_state = task.get("state")
                print(f"state: {last_state}  {task.get('message') or ''}")
            for a in now.get("pending_approvals", []):
                if a["task_id"] == task_id and a["approval_id"] not in shown:
                    shown.add(a["approval_id"])
                    print(
                        f"  APPROVAL NEEDED: {a['description']}\n"
                        f"    jarvis-desktop approve {a['approval_id']}   (or reject)"
                    )
            question = task.get("question") if last_state == "needs_user_input" else None
            if question and question not in shown:
                shown.add(question)
                print(f"  QUESTION: {question}\n    jarvis-desktop answer {task_id} ...")
            if last_state in ("completed", "failed", "cancelled"):
                return 0 if last_state == "completed" else 1
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
