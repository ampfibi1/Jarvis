"""Logic behind the JARVIS window, kept free of any GUI toolkit so it is testable.

The window hosts the agent (``Runtime``) in a background thread and talks to it
like any local client: over the loopback HTTP API with the per-start token.
That keeps every agent action on the server's own event loop.
"""

from __future__ import annotations

import contextlib
import logging
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any
from urllib.parse import quote, urlencode

import segno

from jarvis_desktop import languages
from jarvis_desktop.client import AgentClient
from jarvis_desktop.config import (
    ConfigError,
    Settings,
    validate_local_ai_url,
    validate_local_model,
    validate_other_ai_url,
    write_setting,
    write_settings,
)
from jarvis_desktop.link.identity import b64
from jarvis_desktop.link.service import LinkService
from jarvis_desktop.orchestration.simple import spoken
from jarvis_desktop.voice.pc_listener import PcListener
from jarvis_desktop.voice.talk import Talk, TalkError

log = logging.getLogger(__name__)

PAIR_SCHEME = "jarvis"
# AI service -> the setting with its model
PAID_MODELS = {"claude": "CLAUDE_MODEL", "openai": "OPENAI_MODEL", "grok": "GROK_MODEL"}
KEY_NOT_USABLE = (
    "JARVIS does not know this kind of key. Open the page of its AI service and paste it "
    "there. For a service that is not in the list, choose Another AI service."
)


def pairing_link(link: LinkService, code: str) -> str:
    """What the QR code holds: this PC's public key, where to find it, the one-time code.

    With a relay it is a web address: a phone's camera opens JARVIS in the browser, and
    the app reads the same code; without a connection to the relay only the app can use it.
    After # nothing is sent to the web server.
    """
    parts = {"k": b64(link.identity.public), "c": code}
    if link.relay:
        parts["i"] = link.identity.room
    if direct := link.direct_addresses():
        parts["d"] = ",".join(direct)
    fields = urlencode(parts, safe=",:")
    return f"{link.relay}/pair#{fields}" if link.relay else f"{PAIR_SCHEME}://pair?{fields}"


def qr_matrix(text: str, border: int = 4) -> list[list[bool]]:
    """QR modules (True = dark). The standard asks for a quiet zone of 4 modules."""
    qr = segno.make(text, error="m", micro=False)
    return [[bool(v) for v in row] for row in qr.matrix_iter(border=border)]


@dataclass
class Pairing:
    code: str
    expires_at: float
    link: str  # what the QR code holds
    browser: bool = False  # it also opens JARVIS in a browser


def _reason(body: Any) -> str:
    """The agent's own words for what went wrong."""
    payload = body.get("payload") if isinstance(body, dict) else None
    text = str((payload or {}).get("message") or "that did not work")
    return f"{text[0].upper()}{text[1:]}".rstrip(".") + "."


class _TalkAgent:
    """What a conversation at this PC needs of the agent, through the same commands and
    checks as from a phone."""

    WAIT_S = 60  # as long as the phone waits for a transcription

    def __init__(self, controller: Controller) -> None:
        self._c = controller
        self._slow: AgentClient | None = None

    def status(self) -> dict[str, Any] | None:
        return self._c.live_status()

    def transcribe(self, sound: bytes) -> tuple[str, str | None]:
        if self._slow is None:
            self._slow = AgentClient(self._c.settings, timeout_s=self.WAIT_S)
        try:
            chosen = self._c.settings.language
            code, body = self._slow.transcribe(sound, chosen)
        except OSError:
            raise TalkError("The AI did not answer. Check the internet connection.") from None
        if code != 200:
            raise TalkError(_reason(body))
        return str(body["text"]), chosen or body.get("language")

    def submit(self, text: str, language: str | None) -> str:
        payload = {"instruction": text, "source": "voice", "language": language}
        body = self._command("task.submit", payload)
        return str(body["payload"]["task"]["task_id"])

    def answer(self, task_id: str, text: str) -> None:
        self._command("task.answer", {"task_id": task_id, "answer": text, "source": "voice"})

    def stop(self) -> None:
        if not self._c.stop():
            raise TalkError("That did not work. Press STOP in the JARVIS window.")

    def voice(self, state: str) -> None:
        if self._c.runtime is not None:
            self._c.runtime.state.set_voice("this PC", state)

    def heard(self, where: str, ms: int) -> None:
        """How fast it was, never what was said."""
        if self._c.runtime is not None:
            self._c.runtime.executor.audit.write("heard", where=where, ms=ms)

    def _command(self, type_: str, payload: dict[str, Any]) -> Any:
        code, body = self._c.client.command(type_, payload)
        if code != 200:
            raise TalkError(_reason(body))
        return body


def _can_be_sent(key: str) -> bool:
    return bool(key) and key.isascii() and not any(c.isspace() for c in key)


class Controller:
    def __init__(self, settings: Settings, runtime: Any = None) -> None:
        self.settings = settings
        languages.use(settings.language)
        self.runtime = runtime
        self._client: AgentClient | None = None
        self._live: dict[str, Any] | None = None
        self._listener: PcListener | None = None

    @property
    def client(self) -> AgentClient:
        if self._client is None:  # token file exists once the server started
            self._client = AgentClient(self.settings, timeout_s=10)
        return self._client

    # --- AI keys ------------------------------------------------------------
    @staticmethod
    def has_api_key() -> bool:
        from jarvis_desktop.security.secrets import get_api_keys

        return bool(get_api_keys())

    def has_ai(self) -> bool:
        return self.settings.local_ai is not None or self.has_api_key()

    @staticmethod
    def saved_services() -> list[str]:
        """AI services with a saved key, in the order JARVIS asks them."""
        from jarvis_desktop.security.secrets import get_api_keys

        return list(get_api_keys())

    def save_api_key(
        self, key: str, page: str | None = None, model: str | None = None
    ) -> str | None:
        """Check the key with its service and store it. Blocks for a few seconds.

        Returns an error message, or None on success. The service is read off the
        key itself, so pasting it on the wrong page still works; ``page`` decides for
        keys that do not tell. ``model`` is for that page's service. Without a key, only
        the model of a saved one changes.
        """
        from jarvis_desktop.security.secrets import clean_key, detect_service, store_api_key

        key = clean_key(key)
        if not key and page in self.saved_services() and model:
            return self._use_model(page, model)
        service = detect_service(key, page)
        if service is None:
            return KEY_NOT_USABLE
        if problem := self.refused(service, key):
            return problem
        if service == page and model and (problem := self._use_model(page, model)):
            return problem
        try:
            store_api_key(key, service)
        except Exception as e:  # keyring backend unavailable
            return f"Could not save the key ({type(e).__name__})."
        if self.runtime is not None:
            self.runtime.reload_api_key()
        return None

    def _use_model(self, service: str, model: str) -> str | None:
        """Which of the paid models to ask. Counts at once."""
        name = PAID_MODELS[service]
        return self._change({name: model}, **{name.lower(): model})

    def _change(self, lines: dict[str, str], **values: Any) -> str | None:
        """Save settings of the AI and use them now. Returns an error message or None."""
        try:
            write_settings(self.settings.data_dir, lines)
        except OSError:
            return "The setting could not be saved. Is the disk full?"
        self.settings = replace(self.settings, **values)
        if self.runtime is not None:
            self.runtime.settings = replace(self.runtime.settings, **values)
            self.runtime.reload_api_key()
        return None

    def other_models(self, url: str, key: str) -> list[str]:
        """The models of a service JARVIS has no page for. Raises ProviderError with the
        reason if it does not answer. Blocks for a few seconds."""
        import asyncio

        from jarvis_desktop.ai.compatible import CompatibleProvider, other_service
        from jarvis_desktop.ai.provider import ProviderError
        from jarvis_desktop.security.secrets import clean_key

        try:
            service = other_service(validate_other_ai_url(url))
        except ConfigError as e:
            raise ProviderError(str(e)) from None
        key = clean_key(key) or self._other_key(service.url)
        if not _can_be_sent(key):
            raise ProviderError("Paste the key of this service first.")
        return asyncio.run(CompatibleProvider(service, key, "").models())

    def _other_key(self, url: str) -> str:
        """The saved key, but only for the address it was saved with."""
        from jarvis_desktop.security.secrets import OTHER, get_api_key

        same = self.settings.other_ai is not None and self.settings.other_ai[0] == url
        return (get_api_key(service=OTHER) or "") if same else ""

    def save_other_ai(self, url: str, key: str, model: str) -> str | None:
        """Use a service JARVIS has no page for. Blocks for a few seconds."""
        from jarvis_desktop.ai.provider import ProviderError
        from jarvis_desktop.security.secrets import OTHER, clean_key, delete_api_key, store_api_key

        if not model.strip():
            return "Press Search and choose a model first."
        try:
            choice = validate_other_ai_url(url), validate_local_model(model.strip())
        except ConfigError as e:
            return str(e)
        key = clean_key(key) or self._other_key(choice[0])
        try:
            self.other_models(choice[0], key)
        except ProviderError as e:
            # Else it may only be offline, or has no list.
            if e.unavailable or not _can_be_sent(key):
                return str(e)
        try:
            store_api_key(key, OTHER)
        except Exception as e:
            return f"Could not save the key ({type(e).__name__})."
        problem = self._change(
            {"JARVIS_OTHER_AI_URL": choice[0], "JARVIS_OTHER_AI_MODEL": choice[1]},
            other_ai=choice,
        )
        if problem:  # the new key must not go to the address of the one before
            with contextlib.suppress(Exception):
                delete_api_key(OTHER)
        return problem

    def refused(self, service: str, key: str) -> str | None:
        """Why the service refuses this key; None if it is fine or cannot be asked now."""
        import asyncio

        from jarvis_desktop.ai.provider import ProviderError
        from jarvis_desktop.runtime import online_provider

        try:
            asyncio.run(online_provider(self.settings, {service: key}).check_key())
        except ProviderError as e:
            return f"{e}. Copy the whole key and try again." if e.unavailable else None
        return None

    def remove_api_key(self, service: str) -> str | None:
        """Delete a saved key; returns an error message or None on success."""
        from jarvis_desktop.security.secrets import AI_SERVICES, OTHER, delete_api_key, get_api_key

        try:
            delete_api_key(service)
        except Exception as e:
            return f"Could not remove the key ({type(e).__name__})."
        if service == OTHER:
            self._change({"JARVIS_OTHER_AI_URL": "", "JARVIS_OTHER_AI_MODEL": ""}, other_ai=None)
        if self.runtime is not None:
            self.runtime.reload_api_key()
        if get_api_key(service=service):
            return f"This key is set by {AI_SERVICES[service][1]} in Windows, not by JARVIS."
        return None

    # --- the user's own AI --------------------------------------------------
    @staticmethod
    def find_local_ai() -> list[tuple[str, str, list[str]]]:
        """(program, address, models) of the AI servers running on this PC."""
        import asyncio

        from jarvis_desktop.ai.local import find_servers

        return asyncio.run(find_servers())

    def set_local_ai(self, choice: tuple[str, str] | None) -> str | None:
        """Use this (address, model) for the screen, or None to go back to the online AI."""
        try:
            url = validate_local_ai_url(choice[0]) if choice else ""
            model = validate_local_model(choice[1]) if choice else ""
        except ConfigError as e:
            return str(e)
        return self._change(  # one without the other would keep JARVIS from starting
            {"JARVIS_LOCAL_AI_URL": url, "JARVIS_LOCAL_AI_MODEL": model},
            local_ai=(url, model) if choice else None,
        )

    # --- the connection to phones -------------------------------------------
    @property
    def link(self) -> LinkService | None:
        return self.runtime.link if self.runtime is not None else None

    def set_direct(self, on: bool) -> None:
        write_setting(self.settings.data_dir, "JARVIS_DIRECT", "true" if on else "false")
        self.settings = replace(self.settings, direct=on)
        if self.runtime is not None:
            self.runtime.set_direct(on)

    # --- questions ----------------------------------------------------------
    def set_ask_every_click(self, on: bool) -> None:
        """Ask before every click, or once per app and before risky steps. Counts at once."""
        mode = "always" if on else "app"
        write_setting(self.settings.data_dir, "JARVIS_AI_CLICK_APPROVAL", mode)
        self.settings = replace(self.settings, ai_click_approval=mode)
        if self.runtime is not None:
            self.runtime.state.tasks.click_approval = mode

    def set_full_access(self, on: bool) -> None:
        """The AI does what is asked without asking for an OK. Counts at once."""
        write_setting(self.settings.data_dir, "JARVIS_FULL_ACCESS", "true" if on else "false")
        self.settings = replace(self.settings, full_access=on)
        if self.runtime is not None:
            self.runtime.executor.full_access = on
            self.runtime.audit.write("full_access", on=on)
            self.runtime.state.tell_status()

    # --- new versions -------------------------------------------------------
    def set_auto_update(self, on: bool) -> None:
        write_setting(self.settings.data_dir, "JARVIS_AUTO_UPDATE", "true" if on else "false")
        self.settings = replace(self.settings, auto_update=on)

    def in_use(self) -> bool:
        """A phone is connected, or JARVIS works or waits for an answer."""
        if self.runtime is not None and self.runtime.state.hub.connections:
            return True
        status = self.live_status() or {}
        task = status.get("active_task")
        return bool(status.get("busy")) or bool(
            task and task.get("state") not in ("completed", "failed", "cancelled")
        )

    # --- one phone only ------------------------------------------------------
    @property
    def handed_to(self) -> dict[str, Any] | None:
        """The phone that alone may use JARVIS now: {"device_id", "name"}."""
        found = (self.live_status() or {}).get("handed_to")
        return found if isinstance(found, dict) else None

    def hand_over(self, device_id: str | None) -> bool:
        """Only this phone uses JARVIS from now on; None: the PC and all phones again."""
        if self.runtime is None:
            return False
        write_setting(self.settings.data_dir, "JARVIS_HANDED_TO", device_id or "")
        done: bool = self.runtime.state.hand_over(device_id)
        return done

    # --- talking at this PC -------------------------------------------------
    def talk(self) -> Talk:
        """A conversation through the microphone of this PC. Off until it is started."""
        from jarvis_desktop.voice import speaker
        from jarvis_desktop.voice.mac_microphone import MacMicrophone
        from jarvis_desktop.voice.microphone import Microphone
        from jarvis_desktop.voice.pulse import PulseMicrophone

        here = {"win32": Microphone, "darwin": MacMicrophone}
        microphone: Any = here.get(sys.platform, PulseMicrophone)
        return Talk(
            _TalkAgent(self),
            microphone,
            speaker.say,
            lambda: self.settings.speak,
            self.listener(),
        )

    def listener(self) -> PcListener | None:
        """Hears short English commands without the internet. It needs the names of what can
        be opened, so there is none if JARVIS itself runs in another program."""
        if self.runtime is None:
            return None
        if self._listener is None:
            tasks = self.runtime.state.tasks
            self._listener = PcListener(
                self.settings.data_dir,
                lambda: self.settings.language,
                lambda: spoken(tasks.simple_names()),
            )
        return self._listener

    def set_pc_voice(self, on: bool) -> None:
        write_setting(self.settings.data_dir, "JARVIS_PC_VOICE", "true" if on else "false")
        self.settings = replace(self.settings, pc_voice=on)

    def set_speak(self, on: bool) -> None:
        write_setting(self.settings.data_dir, "JARVIS_SPEAK", "true" if on else "false")
        self.settings = replace(self.settings, speak=on)

    @staticmethod
    def has_voice(tag: str) -> bool:
        """Whether Windows can read this language aloud. Not in the window's thread."""
        from jarvis_desktop.voice import speaker

        return speaker.has_voice(tag)

    def set_language(self, tag: str) -> None:
        """For what JARVIS hears, says and shows on this PC. Counts at once."""
        write_setting(self.settings.data_dir, "JARVIS_LANGUAGE", tag)
        self.settings = replace(self.settings, language=tag)
        languages.use(tag)

    def answer_approval(self, approval: dict[str, Any], decision: str) -> str | None:
        """The user's click on the PC. Returns an error message, or None on success."""
        code, body = self.client.command(
            "approval.respond",
            {
                "approval_id": approval["approval_id"],
                "decision": decision,
                "step_hash": approval["step_hash"],
            },
        )
        return None if code == 200 else _reason(body)

    def resume_task(self) -> str | None:
        """A paused task goes on. Returns an error message, or None on success."""
        task = (self.live_status() or {}).get("active_task") or {}
        code, body = self.client.command("task.resume", {"task_id": task.get("task_id")})
        return None if code == 200 else _reason(body)

    # --- water ball ---------------------------------------------------------
    def set_island(self, on: bool) -> None:
        write_setting(self.settings.data_dir, "JARVIS_ISLAND", "true" if on else "false")
        self.settings = replace(self.settings, island=on)

    def before_pointer(self, call: Callable[[int, int], None] | None) -> None:
        """Run ``call(x, y)`` just before JARVIS moves the mouse there."""
        if self.runtime is not None:
            self.runtime.adapter.before_pointer = call

    # --- agent --------------------------------------------------------------
    def live_status(self) -> dict[str, Any] | None:
        """The status straight from the agent in this process, without a request."""
        from jarvis_desktop.api.app import status_payload

        if self.runtime is None:
            return None
        try:
            self._live = status_payload(self.runtime.state)
        except RuntimeError:  # a list changed in the agent's thread while it was read
            log.debug("status read again next time")
        return self._live

    def status(self) -> dict[str, Any] | None:
        try:
            code, body = self.client.status()
        except Exception:
            return None
        if code != 200 or not isinstance(body, dict):
            return None
        payload = body.get("payload")
        return payload if isinstance(payload, dict) else None

    def stop(self) -> bool:
        if self.runtime is not None:
            # At once, like the keys for STOP. A request could wait behind other work.
            self.runtime.state.stop_from_thread("window")
            return True
        code, _ = self.client.stop()
        return code == 200

    def resume(self) -> bool:
        code, _ = self.client.resume()
        return code == 200

    def start_pairing(self) -> Pairing:
        code, body = self.client.request("POST", "/v1/pairing/start")
        if code != 200:
            raise RuntimeError("could not start pairing")
        link = self.link
        if link is None or not link.online:
            raise RuntimeError("no connection for phones yet")
        return Pairing(
            code=str(body["code"]),
            expires_at=time.monotonic() + float(body["expires_in_s"]),
            link=pairing_link(link, str(body["code"])),
            browser=link.relay_online,
        )

    def devices(self) -> list[dict[str, Any]]:
        code, body = self.client.request("GET", "/v1/devices")
        if code != 200:
            return []
        return [d for d in body.get("devices", []) if not d.get("revoked_at")]

    def tasks(self, limit: int = 6) -> list[dict[str, Any]]:
        """The last tasks, the newest first."""
        code, body = self.client.request("GET", f"/v1/tasks?limit={limit}")
        return list(body.get("tasks", [])) if code == 200 else []

    def revoke(self, device_id: str) -> bool:
        code, _ = self.client.request("POST", f"/v1/devices/{quote(device_id, safe='')}/revoke")
        return code == 200
