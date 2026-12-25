"""A conversation at the PC: press once, then just talk.

listening → (speech, then a pause) → thinking → working → speaking → listening again. It
follows the phone (apps/mobile/src/features/voice/useConversation.ts), with the same rules:
an OK is always given with the mouse, never by voice, because the microphone also hears the
television. Pressing again, or 15 seconds of silence, ends it. A task goes on without it.
"""

from __future__ import annotations

import collections
import logging
import threading
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass, replace
from typing import Any, Literal, Protocol

from jarvis_desktop.voice import phrases
from jarvis_desktop.voice.hearing import FRAME_MS, SILENCE, Ear, level, wav
from jarvis_desktop.voice.microphone import MicrophoneError

log = logging.getLogger(__name__)

Phase = Literal["off", "listening", "hearing", "thinking", "working", "approval", "speaking"]
FINISHED = ("completed", "failed", "cancelled")
BEFORE_MS = 800  # kept from before the first loud moment, so no word loses its start
MUTED_MS = 2000


@dataclass(frozen=True)
class View:
    """What the PC shows of the conversation."""

    phase: Phase = "off"
    heard: str | None = None
    reply: str | None = None
    problem: str | None = None
    help: str | None = None  # what solves the problem: "ai", "resume" or "microphone"


class TalkError(Exception):
    def __init__(self, message: str, help_: str | None = None) -> None:
        super().__init__(message)
        self.help = help_


class Agent(Protocol):
    def status(self) -> dict[str, Any] | None: ...
    def transcribe(self, sound: bytes) -> tuple[str, str | None]: ...
    def submit(self, text: str, language: str | None) -> str: ...
    def answer(self, task_id: str, text: str) -> None: ...
    def stop(self) -> None: ...
    def voice(self, state: str) -> None: ...


class Source(Protocol):
    def read(self) -> bytes: ...


class _Ended(Exception):
    pass


class Talk:
    def __init__(
        self,
        agent: Agent,
        microphone: Callable[[], AbstractContextManager[Source]],
        speak: Callable[[str, str | None, threading.Event], None],
        aloud: Callable[[], bool],
    ) -> None:
        self._agent, self._microphone, self._speak = agent, microphone, speak
        self.aloud = aloud
        self.view = View()
        self.loudness = 0.0  # 0 to 1, moves the water
        self.poll_s = 0.15
        self._lock = threading.Lock()
        self._ended = threading.Event()  # of the conversation that runs now
        self._thread: threading.Thread | None = None
        self._background: float | None = None
        self._language: str | None = None
        self._told = "off"

    # --- for the window and the shortcut, from any thread ------------------------------
    @property
    def on(self) -> bool:
        return self.view.phase != "off"

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        with self._lock:
            if self.on:
                return
            self._ended = threading.Event()
            self.view = View("listening")
            self._thread = threading.Thread(
                target=self._run, args=(self._ended,), name="jarvis-talk", daemon=True
            )
            self._thread.start()

    def end(self) -> None:
        with self._lock:
            if not self.on:
                return
            self._ended.set()
            self.view = replace(self.view, phase="off")
            self.loudness = 0.0
        self._tell("off")

    def toggle(self) -> None:
        if self.on:
            self.end()
        else:
            self.start()

    def forget(self) -> None:
        """What was said is no longer shown."""
        with self._lock:
            if not self.on:
                self.view = View()

    # --- the conversation --------------------------------------------------------------
    def _show(self, ended: threading.Event, **change: Any) -> None:
        with self._lock:
            if ended.is_set():
                raise _Ended
            before, self.view = self.view.phase, replace(self.view, **change)
        if self.view.phase != before:
            self._tell(self.view.phase)

    def _tell(self, phase: Phase) -> None:
        said = {"listening": "listening", "hearing": "listening", "thinking": "thinking"}
        voice = said.get(phase, "off")
        if voice == self._told:
            return
        self._told = voice
        try:
            self._agent.voice(voice)
        except Exception:  # only for the look of the ball
            log.debug("could not show that JARVIS listens")

    def _run(self, ended: threading.Event) -> None:
        try:
            self._check()
            self._tell("listening")
            while self._turn(ended):
                pass
        except _Ended:
            pass
        except (TalkError, MicrophoneError) as e:
            self._problem(ended, str(e), e.help)
        except Exception:
            log.exception("the conversation stopped")
            self._problem(ended, "Something went wrong. Press Talk to try again.", None)
        finally:
            if not ended.is_set():  # else: end() did this, and another one may be on
                self.end()

    def _problem(self, ended: threading.Event, text: str, help_: str | None) -> None:
        with self._lock:
            if not ended.is_set():
                self.view = replace(self.view, problem=text, help=help_)

    def _check(self) -> None:
        status = self._agent.status()
        if status is None:
            raise TalkError("JARVIS is not running. Close and reopen its window.")
        if status.get("state") == "stopped":
            raise TalkError("JARVIS is stopped. Nothing runs until you press Resume.", "resume")
        if not status.get("can_listen"):
            raise TalkError("JARVIS needs a free AI key to understand your voice.", "ai")

    def _turn(self, ended: threading.Event) -> bool:
        """The user says something, and it is done. False ends the conversation."""
        if (self._agent.status() or {}).get("state") == "stopped":  # STOP was pressed
            return False
        self._show(ended, phase="listening")
        sound = self._listen(ended)
        if sound is None:
            return False
        self._show(ended, phase="thinking", problem=None, help=None)
        try:
            text, language = self._agent.transcribe(sound)
            text = text.strip()
            if not text:
                return True
            self._language = language
            self._show(ended, heard=text, reply=None)
            if phrases.is_stop(text):
                self._agent.stop()
                self._say(ended, phrases.say("stopped", language))
                return False  # nothing runs until Resume is pressed
            task_id = self._give(text, language)
        except TalkError as e:
            self._show(ended, problem=str(e), help=e.help)
            self._aloud(ended, str(e))
            return e.help is None
        self._show(ended, phase="working")
        self._follow(ended, task_id)
        return True

    def _listen(self, ended: threading.Event) -> bytes | None:
        """What was said, or None when nobody spoke."""
        ear = Ear(self._background)
        frames: collections.deque[bytes] | list[bytes]
        frames = collections.deque(maxlen=BEFORE_MS // FRAME_MS)
        silent = 0
        try:
            with self._microphone() as microphone:
                while True:
                    frame = microphone.read()
                    if ended.is_set():
                        raise _Ended
                    db = level(frame)
                    silent = silent + 1 if db == SILENCE else 0
                    if silent * FRAME_MS >= MUTED_MS and ear.state == "waiting":
                        raise MicrophoneError(
                            "The microphone gives no sound at all. Is it muted or switched off?"
                        )
                    frames.append(frame)
                    before, now = ear.state, ear.feed(db)
                    self.loudness = ear.loudness
                    if now == "speaking" and before == "waiting":
                        frames = list(frames)
                        self._show(ended, phase="hearing")
                    elif now == "waiting" and before == "speaking":  # it was only noise
                        frames = collections.deque(maxlen=BEFORE_MS // FRAME_MS)
                        self._show(ended, phase="listening")
                    elif now == "done":
                        return wav(frames)
                    elif now == "nothing":
                        return None
        finally:
            self.loudness = 0.0
            self._background = ear.background

    def _give(self, text: str, language: str | None) -> str:
        """An answer when JARVIS asked something here, else a new task."""
        task = (self._agent.status() or {}).get("active_task") or {}
        task_id = str(task.get("task_id"))
        if task.get("state") == "needs_user_input" and _from_here(task):
            self._agent.answer(task_id, text)
            return task_id
        return self._agent.submit(text, language)

    def _follow(self, ended: threading.Event, task_id: str) -> None:
        """Until the task ends or asks something. Its steps are not read out."""
        asked: set[str] = set()
        while not ended.wait(self.poll_s):
            status = self._agent.status()
            if status is None:
                raise TalkError("JARVIS stopped working. Close and reopen its window.")
            task = status.get("active_task") or {}
            if task.get("task_id") != task_id:  # another one began since
                return
            state = task.get("state")
            waiting = [a for a in status["pending_approvals"] if a.get("task_id") == task_id]
            if waiting:
                a = waiting[0]
                self._show(ended, phase="approval")
                if a["approval_id"] not in asked:
                    asked.add(a["approval_id"])
                    need = phrases.say("needOk", self._language)
                    self._aloud(ended, f"{need} {a['description'].rstrip('.。।')}.")
                continue
            # An answer is taken at once, but the task reads it a moment later.
            asks = state == "needs_user_input" and task.get("question")
            if asks or state in FINISHED:
                self._say(ended, _words(task, self._language))
                return
            self._show(ended, phase="working")
        raise _Ended

    def _say(self, ended: threading.Event, text: str) -> None:
        self._show(ended, phase="speaking", reply=text)
        self._aloud(ended, text)

    def _aloud(self, ended: threading.Event, text: str) -> None:
        if text and self.aloud() and not ended.is_set():
            self._speak(text, self._language, ended)


def _from_here(task: dict[str, Any]) -> bool:
    return task.get("origin_device") in (None, "this PC")


def _words(task: dict[str, Any], language: str | None) -> str:
    """What JARVIS says when a task ends or asks, like reply.ts on the phone."""
    message = str(task.get("message") or "").strip()
    state = task.get("state")
    if state == "completed":
        return message or phrases.say("done", language)
    if state == "failed":
        return f"{phrases.say('failed', language)} {message}".strip()
    if state == "cancelled":
        return phrases.say("stopped", language)
    return str(task.get("question") or phrases.say("needInfo", language))
