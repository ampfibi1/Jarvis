"""A conversation at the PC: press once, then just talk.

A short English command that the listener on this PC knows runs after half a second of quiet.
All other words go to the online service then too, while JARVIS goes on listening: the answer
counts only if nobody goes on talking.

listening → (speech, then a pause) → thinking → working → speaking → listening again. It
follows the phone (apps/mobile/src/features/voice/useConversation.ts), with the same rules:
an OK is always given with the mouse, never by voice, because the microphone also hears the
television. Pressing again, or 15 seconds of silence, ends it. A task goes on without it.
STOP ends it at once, wherever it is pressed: the microphone goes off, and so does the voice.
"""

from __future__ import annotations

import collections
import logging
import threading
import time
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass, replace
from typing import Any, Literal, Protocol

from jarvis_desktop.languages import chosen, said, tr
from jarvis_desktop.voice import phrases
from jarvis_desktop.voice.hearing import (
    COMMAND_SILENCE_MS,
    FRAME_MS,
    SILENCE,
    Ear,
    level,
    wav,
)
from jarvis_desktop.voice.microphone import MicrophoneError

log = logging.getLogger(__name__)

Phase = Literal["off", "listening", "hearing", "thinking", "working", "approval", "speaking"]
FINISHED = ("completed", "failed", "cancelled")
MAX_EARLY = 2  # tries in one sentence, to spare the free limits of the service
BEFORE_MS = 800  # kept from before the first loud moment, so no word loses its start
MUTED_MS = 2000
NO_SOUND = "There is no sound from the microphone. Is it muted or switched off?"
NOT_HEARD = "I did not hear you. Speak a little louder, or come closer to the microphone."


@dataclass(frozen=True)
class View:
    """What the PC shows of the conversation."""

    phase: Phase = "off"
    heard: str | None = None
    reply: str | None = None
    problem: str | None = None
    note: str | None = None  # nothing to do about it, only good to know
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
    def heard(self, where: Literal["here", "online"], ms: int) -> None: ...


class Source(Protocol):
    def read(self) -> bytes: ...


class Sentence(Protocol):
    """One sentence for the listener on this PC, while it is spoken."""

    def feed(self, frame: bytes) -> None: ...
    def command(self) -> str | None: ...


class Listener(Protocol):
    """Knows short English commands without the internet (voice/pc_listener.py)."""

    @property
    def note(self) -> str | None: ...
    def begin(self) -> None: ...
    def sentence(self) -> Sentence | None: ...  # None: it is not ready, or not there
    def end(self) -> None: ...


class _Ended(Exception):
    pass


class _Early:
    """The words so far, on their way to the online service while JARVIS goes on listening."""

    def __init__(self, write_down: Callable[[bytes], tuple[str, str | None]], sound: bytes) -> None:
        self._words: tuple[str, str | None] | None = None
        self._error: Exception | None = None

        def ask() -> None:
            try:
                self._words = write_down(sound)
            except Exception as e:  # told only if these words are the ones that count
                self._error = e

        self._thread = threading.Thread(target=ask, name="jarvis-talk-early", daemon=True)
        self._thread.start()

    def words(self) -> tuple[str, str | None]:
        self._thread.join()
        if self._error is not None:
            raise self._error
        assert self._words is not None  # either words or an error
        return self._words


@dataclass(frozen=True)
class _Heard:
    ended_at: float  # when the last word was over
    command: str | None = None  # heard by the listener on this PC
    early: _Early | None = None  # sent already, and nobody has spoken since
    sound: bytes = b""


class Talk:
    def __init__(
        self,
        agent: Agent,
        microphone: Callable[[], AbstractContextManager[Source]],
        speak: Callable[[str, str | None, threading.Event], None],
        aloud: Callable[[], bool],
        listener: Listener | None = None,
    ) -> None:
        self._agent, self._microphone, self._speak = agent, microphone, speak
        self._listener = listener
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
        self._sound = False  # the microphone gave some in this conversation
        self._stopping = False  # the user said "stop", and JARVIS still confirms it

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
            self._sound = self._stopping = False
            self.view = View("listening")
            self._thread = threading.Thread(
                target=self._run, args=(self._ended,), name="jarvis-talk", daemon=True
            )
            self._thread.start()

    def end(self) -> None:
        self._finish(self._ended)

    def _finish(self, ended: threading.Event) -> None:
        """Ends this conversation, not one that was begun since."""
        with self._lock:
            if ended.is_set() or ended is not self._ended or not self.on:
                return
            ended.set()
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
            self.view = replace(self.view, note=self._note(), **change)
            self._tell(self.view.phase)

    def _note(self) -> str | None:
        note = self._listener.note if self._listener else None
        return tr(note) if note else None

    def _tell(self, phase: Phase) -> None:
        """With the lock held: what is told last must be what is so."""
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
            if self._listener:
                self._listener.begin()
            self._show(ended)
            threading.Thread(
                target=self._watch, args=(ended,), name="jarvis-talk-stop", daemon=True
            ).start()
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
            if self._listener:
                self._listener.end()
            self._finish(ended)

    def _watch(self, ended: threading.Event) -> None:
        """STOP also ends what waits: the microphone, the AI, the voice."""
        while not ended.wait(self.poll_s):
            if self._stopped() and not self._stopping:
                self._finish(ended)

    def _stopped(self) -> bool:
        return (self._agent.status() or {}).get("state") == "stopped"

    def _problem(self, ended: threading.Event, text: str, help_: str | None) -> None:
        with self._lock:
            if not ended.is_set():
                self.view = replace(self.view, problem=said(text), help=help_)

    def _check(self) -> None:
        status = self._agent.status()
        if status is None:
            raise TalkError("JARVIS is not running. Close and reopen its window.")
        if status.get("state") == "stopped":
            raise TalkError("JARVIS is stopped. Nothing runs until you press Resume.", "resume")
        if phone := status.get("handed_to"):
            raise TalkError(
                f"JARVIS is handed over to {phone['name']}. Only that phone uses it now.",
                "take_back",
            )
        if not status.get("can_listen"):
            raise TalkError("JARVIS needs a free AI key to understand your voice.", "ai")

    def _turn(self, ended: threading.Event) -> bool:
        """The user says something, and it is done. False ends the conversation."""
        if self._stopped():
            return False
        self._show(ended, phase="listening")
        heard = self._listen(ended)
        if heard is None:
            return False
        self._show(ended, phase="thinking", problem=None, help=None)
        try:
            text, language = self._words(heard)
            text = text.strip()
            if not text:
                return True
            took = max(0, round((time.monotonic() - heard.ended_at) * 1000))
            self._agent.heard("here" if heard.command else "online", took)
            self._language = language
            self._show(ended, heard=text, reply=None)
            if phrases.is_stop(text):
                self._stopping = True
                self._agent.stop()
                self._say(ended, phrases.say("stopped", language))
                return False  # nothing runs until Resume is pressed
            task_id = self._give(text, language)
        except TalkError as e:
            self._show(ended, problem=said(str(e)), help=e.help)
            self._aloud(ended, said(str(e)))
            return e.help is None
        self._show(ended, phase="working")
        self._follow(ended, task_id)
        return True

    def _words(self, heard: _Heard) -> tuple[str, str | None]:
        if heard.command:
            return heard.command, "en"
        return heard.early.words() if heard.early else self._agent.transcribe(heard.sound)

    def _listen(self, ended: threading.Event) -> _Heard | None:
        """What was said, or None when nobody spoke any more."""
        ear = Ear(self._background)
        sentence: Sentence | None = None
        early: _Early | None = None
        tries = 0
        asked = False  # in this pause
        ended_at = time.monotonic()
        frames: collections.deque[bytes] | list[bytes]
        frames = collections.deque(maxlen=BEFORE_MS // FRAME_MS)
        frames_read = 0
        try:
            with self._microphone() as microphone:
                while True:
                    frame = microphone.read()
                    if ended.is_set():
                        raise _Ended
                    db = level(frame)
                    # Some microphones take all noise away and send nothing until somebody
                    # speaks. So this only says it, and goes on listening.
                    self._sound = self._sound or db != SILENCE
                    frames_read += 1
                    if frames_read * FRAME_MS == MUTED_MS and not self._sound:
                        self._show(ended, problem=tr(NO_SOUND))
                    frames.append(frame)
                    before, now = ear.state, ear.feed(db)
                    self.loudness = ear.loudness
                    if now == "speaking" and before == "waiting":
                        frames = list(frames)
                        self._show(ended, phase="hearing", problem=None)
                    if now == "speaking" and sentence is not None:
                        sentence.feed(frame)
                    elif (
                        now == "speaking"
                        and self._listener
                        and (sentence := self._listener.sentence()) is not None
                    ):  # it may get ready while somebody speaks: then it hears all of it
                        for f in frames:
                            sentence.feed(f)
                    if now == "speaking" and not ear.quiet_ms:
                        ended_at, asked, early = time.monotonic(), False, None
                    elif (
                        now == "speaking"
                        and not asked
                        and ear.quiet_ms >= COMMAND_SILENCE_MS
                        and ear.spoke
                    ):
                        asked = True
                        if sentence is not None and (command := sentence.command()):
                            return _Heard(ended_at, command=command)
                        if tries < MAX_EARLY:
                            tries += 1
                            early = _Early(self._agent.transcribe, wav(frames))
                    if self.view.note != self._note():
                        self._show(ended)
                    if now == "waiting" and before == "speaking":  # it was only noise
                        sentence = None
                        frames = collections.deque(maxlen=BEFORE_MS // FRAME_MS)
                        self._show(ended, phase="listening")
                    elif now == "done":
                        return _Heard(ended_at, early=early, sound=b"" if early else wav(frames))
                    elif now == "nothing":
                        if not self._sound:
                            raise MicrophoneError(NO_SOUND)
                        if self.view.heard is None and self.view.problem is None:
                            raise TalkError(NOT_HEARD)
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
            if status is not None and status.get("state") == "stopped":
                raise _Ended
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
            self._speak(text, self._language or chosen(), ended)


def _from_here(task: dict[str, Any]) -> bool:
    return task.get("origin_device") in (None, "this PC")


def _words(task: dict[str, Any], language: str | None) -> str:
    """What JARVIS says when a task ends or asks, like reply.ts on the phone."""
    message = said(str(task.get("message") or "").strip())
    state = task.get("state")
    if state == "completed":
        return message or phrases.say("done", language)
    if state == "failed":
        return f"{phrases.say('failed', language)} {message}".strip()
    if state == "cancelled":
        return phrases.say("stopped", language)
    return str(task.get("question") or phrases.say("needInfo", language))
