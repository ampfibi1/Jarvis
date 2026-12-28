"""The running agent: adapter, executor, API state and HTTP server in one object.

Used by ``jarvis-desktop serve`` (console, server on the main thread) and by the
setup window (server on a background thread, window on the main thread).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import socket
import sys
import threading
import time
from collections.abc import Mapping
from dataclasses import replace
from typing import TYPE_CHECKING, Any

from jarvis_desktop.config import ConfigError, Settings
from jarvis_desktop.logging_setup import REDACTOR
from jarvis_desktop.security.scope import own_pages
from jarvis_desktop.tools.keys import STOP_HOTKEY_LABEL

if TYPE_CHECKING:
    from jarvis_desktop.orchestration.app_names import AppNames

log = logging.getLogger("jarvis_desktop")


# At sign-in, when JARVIS starts, Windows may be too busy to list the Start menu.
APPS_AGAIN_S = (20, 60, 300)
# How often the AI is asked for the names of the apps, and how long to wait if it cannot.
NAMES_TRIES, NAMES_AGAIN_S = 3, 600.0


class AdminRefusedError(ConfigError):
    """The agent must not run elevated."""


def build_adapter(use_fake: bool, abort: threading.Event, apps: Any) -> Any:
    if use_fake:
        from jarvis_desktop.tools.fake import FakeDesktopAdapter

        adapter = FakeDesktopAdapter(abort=abort)
        # Installed apps "open" when launched, from their real (trusted) location.
        paths = {}
        for app_id in apps.installed_ids():
            exe = apps.resolve_executable(app_id)
            paths[apps.entry(app_id).process_name] = str(exe)
            adapter.launch_creates[exe.name.lower()] = apps.entry(app_id).process_name
        adapter.add_window(
            "notepad.exe", "Untitled - Notepad (fake)", image_path=paths.get("notepad.exe")
        )
        adapter.foreground = adapter.windows[0].hwnd
        return adapter
    if sys.platform == "win32":
        from jarvis_desktop.tools.win32 import Win32DesktopAdapter

        return Win32DesktopAdapter(abort=abort)
    if sys.platform == "darwin":
        from jarvis_desktop.tools.mac import MacDesktopAdapter

        return MacDesktopAdapter(abort=abort)
    if sys.platform != "linux":
        raise ConfigError("JARVIS controls Windows, Linux and Mac. Use 'serve --fake' elsewhere.")
    from jarvis_desktop.tools import linux_apps

    if problem := linux_apps.session_problem():
        raise ConfigError(problem)
    from jarvis_desktop.tools.x11 import X11DesktopAdapter

    adapter_x11 = X11DesktopAdapter(abort=abort)
    adapter_x11.wake()
    return adapter_x11


def stop_hotkey(on_press: Any) -> Any:
    if sys.platform == "win32":
        from jarvis_desktop.tools import win32

        return win32.StopHotkey(on_press)
    if sys.platform == "darwin":
        from jarvis_desktop.tools import mac

        return mac.StopHotkey(on_press)
    from jarvis_desktop.tools import x11

    return x11.StopHotkey(on_press)


def talk_hotkey(on_press: Any) -> Any:
    if sys.platform == "win32":
        from jarvis_desktop.tools import win32

        return win32.TalkHotkey(on_press)
    if sys.platform == "darwin":
        from jarvis_desktop.tools import mac

        return mac.TalkHotkey(on_press)
    from jarvis_desktop.tools import x11

    return x11.TalkHotkey(on_press)


def build_provider(settings: Settings, keys: Mapping[str, str]) -> Any:
    """The AI to use: the user's own if there is one, else the online ones."""
    online = online_provider(settings, keys)
    if settings.local_ai is None:
        return online
    from jarvis_desktop.ai.local import LocalProvider, OwnAiFirst

    return OwnAiFirst(LocalProvider(*settings.local_ai), online)


def online_provider(settings: Settings, keys: Mapping[str, str]) -> Any:
    """The AI for these keys (service -> key). With several, each backs up the others."""
    from jarvis_desktop.security.secrets import CLAUDE, GEMINI, GROK, OPENAI, OPENROUTER, OTHER

    providers: list[Any] = []
    for key in keys.values():
        REDACTOR.add_secret(key)
    # Paid ones first: who pays for one wants it used. The free ones are the reserve.
    if keys.get(CLAUDE):
        from jarvis_desktop.ai.claude import ClaudeProvider

        providers.append(ClaudeProvider(keys[CLAUDE], settings.claude_model))
    if keys.get(OPENAI) or keys.get(GROK) or keys.get(OTHER):
        from jarvis_desktop.ai.compatible import (
            GROK_API,
            OPENAI_API,
            CompatibleProvider,
            other_service,
        )

        if keys.get(OPENAI):
            providers.append(CompatibleProvider(OPENAI_API, keys[OPENAI], settings.openai_model))
        if keys.get(GROK):
            providers.append(CompatibleProvider(GROK_API, keys[GROK], settings.grok_model))
        if keys.get(OTHER) and settings.other_ai is not None:
            url, model = settings.other_ai
            providers.append(CompatibleProvider(other_service(url), keys[OTHER], model))
    if keys.get(GEMINI):  # before OpenRouter: better at voice and at most languages
        from jarvis_desktop.ai.gemini import GeminiProvider

        providers.append(
            GeminiProvider(
                keys[GEMINI],
                settings.gemini_text_model,
                settings.gemini_transcribe_model,
                settings.gemini_fallback_models,
            )
        )
    if keys.get(OPENROUTER):
        from jarvis_desktop.ai.openrouter import OpenRouterProvider

        providers.append(OpenRouterProvider(keys[OPENROUTER], settings.openrouter_models))
    if len(providers) < 2:
        return providers[0] if providers else None
    from jarvis_desktop.ai.multi import MultiProvider

    listeners = sum(getattr(p, "can_listen", True) for p in providers)
    for p in providers:
        p.alone = False
        # Leave time for the next service. The phone waits 60 s for a transcription.
        p.decide_budget_s = 45.0
        p.transcribe_budget_s = 52.0 / max(2, listeners)
    return MultiProvider(providers)


class PortTakenError(RuntimeError):
    """JARVIS runs already, or another program uses its port."""


def address_family(host: str) -> socket.AddressFamily:
    return socket.AF_INET6 if ":" in host else socket.AF_INET


def claim_port(host: str, port: int) -> socket.socket:
    """Listen at once. Whoever starts second must notice it before it touches the token
    file and the tasks of the first."""
    sock = socket.socket(address_family(host))
    try:
        if sys.platform != "win32":  # Windows would let two programs share the port
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((host, port))
        sock.listen()
    except OSError as e:
        sock.close()
        raise PortTakenError(f"port {port} is taken") from e
    return sock


def free_port(host: str) -> int:
    """For a PC where another program has ours. The next one must be free too (direct_port)."""
    for port in (8785, 8805, 18765, 28765, 38765, 48765):
        with contextlib.suppress(PortTakenError):
            claim_port(host, port).close()
            claim_port(host, port + 1).close()
            return port
    raise PortTakenError("no free port")


def direct_port(settings: Settings) -> int:
    """Next to the API's own port, which stays on the loopback address. 0: off."""
    return settings.port + 1 if settings.direct and settings.port < 65535 else 0


class Runtime:
    def __init__(self, settings: Settings, use_fake: bool = False) -> None:
        import uvicorn

        from jarvis_desktop.api.app import AgentState, create_app
        from jarvis_desktop.link.identity import load_identity
        from jarvis_desktop.link.service import LinkService
        from jarvis_desktop.orchestration.executor import Executor
        from jarvis_desktop.orchestration.killswitch import KillSwitch
        from jarvis_desktop.security.apps import AppResolver, load_apps
        from jarvis_desktop.security.auth import generate_token, write_token_file
        from jarvis_desktop.security.default_browser import default_browser, with_default_browser
        from jarvis_desktop.security.secrets import get_api_keys
        from jarvis_desktop.storage.audit import AuditLog
        from jarvis_desktop.storage.database import Database
        from jarvis_desktop.storage.memory import MemoryStore
        from jarvis_desktop.storage.routines import RoutineStore
        from jarvis_desktop.tools.registry import ToolContext

        self.settings = settings
        self.use_fake = use_fake
        if sys.platform == "win32" and not use_fake:
            from jarvis_desktop.tools import win32

            # Must run before any screen/window call so coordinates are physical pixels.
            log.info("dpi awareness", extra={"fields": {"mode": win32.set_dpi_awareness()}})
            if win32.is_process_elevated():
                raise AdminRefusedError("refusing to run as Administrator; start JARVIS normally")

        elif not use_fake:
            from jarvis_desktop.tools import linux_apps

            if linux_apps.is_root():
                raise AdminRefusedError("refusing to run as root; start JARVIS as yourself")

        self._socket = claim_port(settings.bind_host, settings.port)  # a loopback address
        kill = KillSwitch()
        own_list = settings.apps_file is not None and settings.apps_file.exists()
        listed, browser = with_default_browser(
            load_apps(settings.apps_file),
            None if use_fake else default_browser(),
            may_add=not own_list,
        )
        apps = AppResolver(listed, default_browser=browser)
        self.adapter = build_adapter(use_fake, kill.event, apps)
        self.audit = AuditLog(settings.audit_path, verbose=settings.audit_verbose)
        ctx = ToolContext(
            self.adapter, apps, kill, screenshot_max_width=settings.screenshot_max_width
        )
        self.ctx = ctx
        self.executor = Executor(ctx, self.audit, timeout_s=settings.tool_timeout_s)
        self.provider = build_provider(settings, get_api_keys())
        self.db = Database(settings.db_path)
        ctx.memory = MemoryStore(self.db)
        ctx.routines = RoutineStore(self.db)
        self._closed = False
        self._ask_names = threading.Event()  # set when another AI is connected, and at the end
        threading.Thread(target=self._know_apps, name="jarvis-apps", daemon=True).start()
        token = generate_token()
        REDACTOR.add_secret(token)
        self.token_path = write_token_file(settings.data_dir, token)
        self.state = AgentState(
            token=token,
            port=settings.port,
            address=settings.address,
            executor=self.executor,
            db=self.db,
            provider_factory=lambda: self.provider,
            public_hostnames=settings.public_hostnames,
            max_task_steps=settings.max_task_steps,
            send_screenshot=settings.planner_send_screenshot,
            click_approval=settings.ai_click_approval,
            ai_url_allowlist=settings.ai_url_allowlist,
            own_pages=own_pages(
                settings.relay, settings.port, settings.public_hostnames, settings.address
            ),
            approval_timeout_s=settings.approval_timeout_s,
        )
        self.executor.full_access = settings.full_access
        if settings.handed_to:
            self.state.hand_over(settings.handed_to)  # not if that phone was removed
        self._log_startup()
        app = create_app(self.state, dev_mode=settings.dev_mode)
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
        self.server = uvicorn.Server(config)
        self.link = LinkService(
            load_identity(settings.data_dir),
            settings.address,
            relay=settings.relay,
            direct_port=direct_port(settings),
        )
        self.hotkey: Any = None

    def _find_apps(self) -> None:
        """List the Start menu in the background; it takes a few seconds."""
        from jarvis_desktop.security.catalog import build_catalog

        for wait in (*APPS_AGAIN_S, None):
            try:
                self.ctx.catalog = build_catalog(self.adapter.installed_apps())
            except Exception as e:  # JARVIS still works with the built-in apps
                log.warning("app list unavailable", extra={"fields": {"error": type(e).__name__}})
                if wait is not None:
                    time.sleep(wait)
                continue
            log.info("installed apps found", extra={"fields": {"count": len(self.ctx.catalog)}})
            return

    def _know_apps(self) -> None:
        """In the background: which apps this PC has, and what people call them."""
        from jarvis_desktop.orchestration.app_names import AppNames

        names = AppNames(self.settings.data_dir / "app_names.json")
        self.ctx.app_names = names.known()
        self._find_apps()
        tries = 0
        while not self._closed:
            self._ask_names.clear()
            tries = 0 if self._learn_names(names) else tries + 1
            wait = NAMES_AGAIN_S if 0 < tries < NAMES_TRIES else None
            if self._ask_names.wait(wait):
                tries = 0

    def _learn_names(self, names: AppNames) -> bool:
        """False if it is worth another try."""
        from jarvis_desktop.security.secrets import get_api_keys

        titles = {app_id: app.name for app_id, app in self.ctx.catalog.items()}
        if not names.missing(titles):
            return True
        try:
            # One of its own: the connections of the other belong to the server's loop.
            ai = build_provider(self.settings, get_api_keys())
            if ai is None:
                return True
            count = asyncio.run(names.learn(ai, titles))
        except Exception as e:  # the built-in names are there all the same
            log.warning("app names not made", extra={"fields": {"error": type(e).__name__}})
            return False
        finally:
            self.ctx.app_names = names.known()
        log.info("app names made", extra={"fields": {"count": count}})
        return True

    def _log_startup(self) -> None:
        s = self.settings
        if self.provider is None:
            log.warning(
                "No AI key: voice and AI tasks are disabled. Add a free key in the "
                "JARVIS window or run 'jarvis-desktop set-api-key'."
            )
        else:
            log.info(
                "AI planner configured",
                extra={
                    "fields": {
                        "service": self.provider.name,
                        "screenshots_to_model": s.planner_send_screenshot,
                    }
                },
            )
            if s.planner_send_screenshot and s.local_ai is None:
                log.warning(
                    "AI tasks send screenshots of your screen to the AI services you added a "
                    "key for. On free tiers they may use this content to improve their products."
                )
        if s.public_hostnames:
            log.info(
                "remote access names accepted",
                extra={"fields": {"hostnames": list(s.public_hostnames)}},
            )

    # --- live changes from the setup window -------------------------------------
    def reload_api_key(self) -> bool:
        """Re-read the AI keys (after a change). True if there is at least one."""
        from jarvis_desktop.security.secrets import get_api_keys

        self.provider = build_provider(self.settings, get_api_keys())
        self._ask_names.set()
        self.state.tell_status()
        return self.provider is not None

    def has_phones(self) -> bool:
        return any(not d["revoked_at"] for d in self.state.devices.list_devices())

    def set_direct(self, on: bool) -> None:
        """Listen for phones on the same Wi-Fi, or stop doing it. Phones reconnect."""
        from jarvis_desktop.link.service import LinkService

        self.settings = replace(self.settings, direct=on)
        old = self.link
        self.link = LinkService(
            old.identity, old.api, relay=old.relay, direct_port=direct_port(self.settings)
        )
        old.stop()
        self.link.start()

    # --- lifecycle --------------------------------------------------------------
    def start_hotkey(self) -> None:
        if self.use_fake:
            return
        self.hotkey = stop_hotkey(lambda: self.state.stop_from_thread("hotkey"))
        if self.hotkey.start():
            log.info(
                "global emergency stop hotkey active",
                extra={"fields": {"hotkey": STOP_HOTKEY_LABEL}},
            )
        else:
            log.warning(
                "could not register the global stop hotkey (another app uses it); "
                "use the phone STOP button or 'jarvis-desktop stop'"
            )

    def run(self) -> None:
        """Serve until asked to exit (blocking)."""
        import contextlib

        s = self.settings
        self.audit.write("agent_start", adapter=self.adapter.name, host=s.bind_host, port=s.port)
        log.info(
            "JARVIS agent listening",
            extra={
                "fields": {
                    "url": f"http://{s.bind_host}:{s.port}",
                    "token_file": str(self.token_path),
                    "adapter": self.adapter.name,
                }
            },
        )
        self.start_hotkey()
        self.link.start()
        try:
            # uvicorn re-raises the captured Ctrl+C after its own shutdown.
            with contextlib.suppress(KeyboardInterrupt):
                self.server.run(sockets=[self._socket])
        finally:
            self.close()

    def request_exit(self) -> None:
        self.server.should_exit = True

    def close(self) -> None:
        """Safe shutdown: stop new actions, release held input, revoke token."""
        if self._closed:
            return
        self._closed = True
        self._ask_names.set()
        from jarvis_desktop.security.auth import remove_token_file

        self.executor.trip("shutdown")
        self._socket.close()
        self.link.stop()
        if self.hotkey is not None:
            self.hotkey.close()
        remove_token_file(self.settings.data_dir)
        self.audit.write("agent_stop")
        self.audit.close()
        self.db.close()
        log.info("JARVIS agent stopped")
