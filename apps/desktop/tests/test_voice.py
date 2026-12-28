"""Talking on the PC, with made-up sound, a made-up microphone and a made-up agent."""

from __future__ import annotations

import importlib.util
import io
import json
import math
import random
import struct
import threading
import time
import wave
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from jarvis_desktop.voice import phrases
from jarvis_desktop.voice.hearing import BYTES, FRAME_MS, RATE, Ear, level, wav
from jarvis_desktop.voice.microphone import MicrophoneError
from jarvis_desktop.voice.talk import Talk, TalkError

ROOT = Path(__file__).resolve().parents[3]


def sound(db: float, ms: int = FRAME_MS, seed: int = 0) -> list[bytes]:
    """Noise this loud, in frames."""
    r = random.Random(seed)  # noqa: S311 - not a secret
    peak = 10 ** (db / 20) * 32768 * math.sqrt(3)
    n = RATE * FRAME_MS // 1000
    return [
        struct.pack(
            f"<{n}h", *(max(-32768, min(32767, int(r.uniform(-peak, peak)))) for _ in range(n))
        )
        for _ in range(ms // FRAME_MS)
    ]


# --- hearing ------------------------------------------------------------------------


def feed(ear: Ear, *parts: tuple[float, int]) -> list[str]:
    """(level, milliseconds) after each other; every state the ear went through."""
    states: list[str] = []
    for db, ms in parts:
        for _ in range(ms // FRAME_MS):
            state = ear.feed(db)
            if not states or states[-1] != state:
                states.append(state)
    return states


def test_level_and_wav() -> None:
    assert level(bytes(BYTES)) == -100
    assert level(sound(-20)[0]) == pytest.approx(-20, abs=1)
    with wave.open(io.BytesIO(wav(sound(-20, 500)))) as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (RATE, 1, 2)
        assert w.getnframes() == RATE // 2


def test_a_sentence_ends_with_a_pause() -> None:
    ear = Ear()
    assert feed(ear, (-65, 1000), (-30, 1500), (-65, 1000)) == ["waiting", "speaking"]
    assert feed(ear, (-65, 300)) == ["speaking", "done"]


def test_a_breath_between_words_does_not_end_it() -> None:
    parts = [(-30, 600), (-62, 700)] * 4
    assert feed(Ear(), *parts) == ["waiting", "speaking"]


def test_a_quiet_microphone_is_heard_too() -> None:
    assert feed(Ear(), (-72, 1000), (-46, 1000), (-72, 1300))[-1] == "done"


def test_a_soft_voice_in_a_quiet_room_is_heard() -> None:
    assert feed(Ear(), (-75, 1000), (-57, 1500), (-75, 1300))[-1] == "done"
    words = [(-57, 400), (-75, 100)] * 5
    assert feed(Ear(), *words, (-75, 1300))[-1] == "done"  # from the first moment on


def test_a_fan_that_starts_is_not_a_soft_voice() -> None:
    assert "done" not in feed(Ear(), (-75, 2000), (-57, 9000))


def test_a_click_or_a_cough_is_not_speech() -> None:
    assert feed(Ear(), (-65, 500), (-15, 100), (-65, 2000)) == ["waiting"]


def test_a_loud_fan_is_not_speech() -> None:
    ear = Ear()
    states = feed(ear, (-36, 14_900))
    assert "done" not in states
    assert feed(ear, (-36, 3000))[-1] == "nothing"


def test_speech_over_a_loud_fan_is_heard() -> None:
    ear = Ear(background=-36)
    assert feed(ear, (-36, 1000), (-15, 1500), (-36, 1300))[-1] == "done"
    assert ear.background == pytest.approx(-36, abs=1)  # known the next time


def test_a_microphone_that_starts_silent_does_not_make_the_room_loud() -> None:
    """Measured on a real one: it takes a moment to come up from nothing."""
    ear = Ear()
    feed(ear, (-97, 100), (-88, 50), (-70, 100), (-48, 1250))
    assert ear.background == pytest.approx(-48, abs=1)  # learned within 1.5 seconds
    assert "done" not in feed(ear, (-48, 5000)) and ear.state == "waiting"


def test_nobody_speaks() -> None:
    assert feed(Ear(), (-65, 15_100)) == ["waiting", "nothing"]


def test_somebody_never_stops() -> None:
    assert feed(Ear(), *[(-30, 800), (-62, 200)] * 32)[-1] == "done"


# --- words --------------------------------------------------------------------------


def test_the_words_are_those_of_the_phone() -> None:
    spec = importlib.util.spec_from_file_location("sync", ROOT / "scripts/sync_words.py")
    assert spec and spec.loader
    sync = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sync)
    here = json.loads(sync.COPY.read_text(encoding="utf-8"))
    assert here == sync.words(), "run: python scripts/sync_words.py"


@pytest.mark.parametrize(
    "said",
    [
        "stop",
        "Stop!",
        "থামো।",
        "thamo",
        "বন্ধ করো",
        "cancel please",
        "jarvis stop",
        "arrête",
        "停止",
        "hör auf",
    ],
)
def test_stop(said: str) -> None:
    assert phrases.is_stop(said)


@pytest.mark.parametrize("said", ["", "stop the music in Spotify", "cancel my meeting", "thamo na"])
def test_not_stop(said: str) -> None:
    assert not phrases.is_stop(said)


def test_sentences_in_the_language_of_the_user() -> None:
    assert phrases.say("done", "fr") == "C'est fait."
    assert phrases.say("done", "banglish") == "Hoyeche."
    assert phrases.say("done", "pt-PT") == "Pronto."
    assert phrases.say("done", "ta-Latn") == phrases.say("done", None) == "Done."


@pytest.mark.parametrize(
    ("text", "language", "voice"),
    [
        ("The result is 408", "en", "en-US"),
        ("ফলাফল ৪০৮", "bn", "bn-BD"),
        ("The file is not in that folder", "bn", "en-US"),  # written in English
        ("परिणाम 408 है", "mr", "mr-IN"),
        ("Le résultat est 408", "fr", "fr-FR"),
        ("Resultado", "pt-PT", "pt-PT"),
        ("結果は408です", "ja", "ja-JP"),
        ("Open Notes, メモを", "pl", "ja-JP"),  # both alphabets together are a quarter
    ],
)
def test_the_voice_fits_what_is_written(text: str, language: str, voice: str) -> None:
    assert phrases.voice_for(text, language) == voice


# --- the conversation ---------------------------------------------------------------


class Agent:
    """What the conversation asks of the agent. Nothing is on another machine."""

    def __init__(self) -> None:
        self.said: list[tuple[str, str | None]] = []  # what the next recordings are
        self.now: dict[str, Any] = {"state": "ready", "can_listen": True, "pending_approvals": []}
        self.calls: list[tuple[Any, ...]] = []
        self.on_submit: Callable[[], None] = lambda: None
        self.problem: TalkError | None = None

    def status(self) -> dict[str, Any] | None:
        return self.now

    def transcribe(self, sound: bytes) -> tuple[str, str | None]:
        assert sound[:4] == b"RIFF"
        self.calls.append(("transcribe",))
        if self.problem:
            raise self.problem
        return self.said.pop(0)

    def submit(self, text: str, language: str | None) -> str:
        self.calls.append(("submit", text, language))
        self.task("executing")
        self.on_submit()
        return "t1"

    def answer(self, task_id: str, text: str) -> None:
        self.calls.append(("answer", task_id, text))
        self.task("completed", message="Saved it.")

    def stop(self) -> None:
        self.calls.append(("stop",))

    def voice(self, state: str) -> None:
        self.calls.append(("voice", state))

    def heard(self, where: str, ms: int) -> None:
        assert ms >= 0
        self.calls.append(("heard", where))

    def task(self, state: str, **more: Any) -> None:
        self.now = {**self.now, "active_task": {"task_id": "t1", "state": state, **more}}

    def did(self, *names: str) -> list[tuple[Any, ...]]:
        return [c for c in self.calls if c[0] in names]


class Microphone:
    """Plays each script once, then silence."""

    def __init__(self, *scripts: list[bytes]) -> None:
        self.scripts = list(scripts)
        self.open = 0
        self.used = 0

    def __call__(self) -> Microphone:
        self.frames = self.scripts.pop(0) if self.scripts else sound(-65, 15_500)
        return self

    def __enter__(self) -> Microphone:
        self.open += 1
        self.used += 1
        return self

    def __exit__(self, *_e: object) -> None:
        self.open -= 1

    def read(self) -> bytes:
        if self.frames:
            return self.frames.pop(0)
        time.sleep(0.005)
        return sound(-65)[0]


class Voice:
    def __init__(self, microphone: Microphone) -> None:
        self.said: list[str] = []
        self.microphone = microphone

    def say(self, text: str, language: str | None, ended: threading.Event) -> None:
        assert self.microphone.open == 0, "it would hear itself"
        self.said.append(text)


SENTENCE = [*sound(-65, 300), *sound(-25, 800), *sound(-65, 1400)]


@pytest.fixture
def agent() -> Agent:
    return Agent()


def talk(agent: Agent, *scripts: list[bytes], listener: Any = None) -> tuple[Talk, Voice]:
    microphone = Microphone(*(list(s) for s in scripts))
    voice = Voice(microphone)
    t = Talk(agent, microphone, voice.say, lambda: True, listener)
    t.poll_s = 0.002
    return t, voice


@pytest.fixture(autouse=True)
def no_threads_left() -> Iterator[None]:
    yield
    end = time.monotonic() + 3
    while any(t.name == "jarvis-talk" for t in threading.enumerate()):
        assert time.monotonic() < end, "a conversation is still running"
        time.sleep(0.01)


def ended(t: Talk, seconds: float = 5) -> None:
    end = time.monotonic() + seconds
    while t.view.phase != "off":
        assert time.monotonic() < end, t.view
        time.sleep(0.002)
    with t._lock:  # the agent is told "off" right after the view, under the same lock
        pass


def until(check: Callable[[], bool], seconds: float = 5) -> None:
    end = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < end
        time.sleep(0.002)


def test_say_something_and_it_is_done(agent: Agent) -> None:
    agent.said = [("Open the calculator", "en")]
    agent.on_submit = lambda: agent.task("completed", message="The calculator is open.")
    t, voice = talk(agent, SENTENCE)
    t.start()
    ended(t)  # nobody says anything more
    assert agent.did("submit") == [("submit", "Open the calculator", "en")]
    assert voice.said == ["The calculator is open."]
    assert t.view.heard == "Open the calculator"
    assert t.view.reply == "The calculator is open."
    told = [c[1] for c in agent.did("voice")]
    assert told[:2] == ["listening", "thinking"] and told[-1] == "off"


def test_silence_is_never_sent(agent: Agent) -> None:
    t, voice = talk(agent)
    t.start()
    ended(t)
    assert not agent.did("transcribe", "submit") and not voice.said


def test_stop_by_voice(agent: Agent) -> None:
    agent.said = [("থামো", "bn")]
    t, voice = talk(agent, SENTENCE, SENTENCE)
    t.start()
    ended(t)
    assert agent.did("stop", "submit") == [("stop",)]
    assert voice.said == [phrases.say("stopped", "bn")]


def test_a_question_is_answered_by_voice(agent: Agent) -> None:
    agent.said = [("Save it", "en"), ("On the desktop", "en")]
    agent.on_submit = lambda: agent.task("needs_user_input", question="Where should I save it?")
    t, voice = talk(agent, SENTENCE, SENTENCE)
    t.start()
    ended(t)
    assert agent.did("submit", "answer") == [
        ("submit", "Save it", "en"),
        ("answer", "t1", "On the desktop"),
    ]
    assert voice.said == ["Where should I save it?", "Saved it."]


def test_it_says_once_that_it_needs_an_ok_and_never_takes_one_by_voice(agent: Agent) -> None:
    agent.said = [("Send it", "en")]
    asks = {"approval_id": "a1", "task_id": "t1", "description": "Click Send."}

    def ask() -> None:
        agent.task("awaiting_approval")
        agent.now["pending_approvals"] = [asks]

    agent.on_submit = ask
    t, voice = talk(agent, SENTENCE)
    t.start()
    until(lambda: t.view.phase == "approval")
    time.sleep(0.05)
    assert voice.said == ["I need your OK on this device: Click Send."]
    microphone = voice.microphone
    assert microphone.open == 0 and microphone.used == 1  # it does not listen meanwhile
    agent.now["pending_approvals"] = []
    agent.task("completed", message="Sent.")
    ended(t)
    assert voice.said[1:] == ["Sent."]


def test_a_question_that_was_just_answered_is_not_asked_again(agent: Agent) -> None:
    agent.said = [("Save it", "en"), ("On the desktop", "en")]
    agent.on_submit = lambda: agent.task("needs_user_input", question="Where?")

    def answer(task_id: str, text: str) -> None:
        agent.task("needs_user_input", question=None)  # the task has not read it yet
        threading.Timer(0.05, lambda: agent.task("completed", message="Saved.")).start()

    agent.answer = answer  # type: ignore[method-assign]
    t, voice = talk(agent, SENTENCE, SENTENCE)
    t.start()
    ended(t)
    assert voice.said == ["Where?", "Saved."]


def test_the_stop_button_ends_it(agent: Agent) -> None:
    agent.said = [("Do something long", "en")]
    t, voice = talk(agent, SENTENCE)
    t.start()
    until(lambda: t.view.phase == "working")
    agent.task("cancelled")
    agent.now["state"] = "stopped"
    ended(t)
    assert voice.said == [] and voice.microphone.used == 1


def test_stop_turns_the_microphone_off_at_once(agent: Agent) -> None:
    t, voice = talk(agent, [])  # a silent room, not played fast
    t.start()
    until(lambda: voice.microphone.open == 1)
    agent.now["state"] = "stopped"
    ended(t, 0.5)
    voice.microphone.frames = list(SENTENCE)
    until(lambda: voice.microphone.open == 0, 0.5)
    assert not agent.did("transcribe")


def test_stop_ends_what_it_reads_aloud(agent: Agent) -> None:
    agent.said = [("What is new?", "en")]
    agent.on_submit = lambda: agent.task("completed", message="A very long story.")
    t, _voice = talk(agent, SENTENCE)
    cut: list[bool] = []
    t._speak = lambda _text, _language, over: cut.append(over.wait(3))
    t.start()
    until(lambda: t.view.phase == "speaking")
    agent.now["state"] = "stopped"
    ended(t, 0.5)
    until(lambda: cut == [True], 0.5)


def test_an_old_conversation_does_not_end_the_next(agent: Agent) -> None:
    t, _voice = talk(agent, [], [])
    t.start()
    old = t._ended
    t.end()
    t.start()
    t._finish(old)
    assert t.on
    t.end()


def test_ending_it_leaves_the_task_running(agent: Agent) -> None:
    agent.said = [("Do something long", "en")]
    t, _voice = talk(agent, SENTENCE)
    t.start()
    until(lambda: t.view.phase == "working")
    t.toggle()
    ended(t)
    assert not agent.did("stop")
    assert agent.did("voice")[-1] == ("voice", "off")


def test_ending_it_while_the_words_are_on_their_way_starts_nothing(agent: Agent) -> None:
    t, _voice = talk(agent, SENTENCE)

    def slow(_sound: bytes) -> tuple[str, str | None]:
        t.end()
        return "Delete everything", "en"

    agent.transcribe = slow  # type: ignore[method-assign]
    t.start()
    ended(t)
    until(lambda: not t.running)
    assert not agent.did("submit")


def test_noise_that_is_not_words_is_ignored(agent: Agent) -> None:
    agent.said = [("  ", None)]
    t, voice = talk(agent, SENTENCE)
    t.start()
    ended(t)
    assert not agent.did("submit") and not voice.said


@pytest.mark.parametrize(
    ("status", "help_"),
    [
        ({"state": "ready", "can_listen": False}, "ai"),
        ({"state": "stopped", "can_listen": True}, "resume"),
        (None, None),
    ],
)
def test_it_says_why_it_cannot_listen(agent: Agent, status: Any, help_: str | None) -> None:
    agent.now = status
    t, voice = talk(agent, SENTENCE)
    t.start()
    ended(t)
    assert t.view.problem and t.view.help == help_
    assert voice.microphone.used == 0


def test_no_microphone(agent: Agent) -> None:
    def none() -> Any:
        raise MicrophoneError("No microphone was found.", "microphone")

    t = Talk(agent, none, lambda *_a: None, lambda: True)
    t.start()
    ended(t)
    assert (t.view.problem, t.view.help) == ("No microphone was found.", "microphone")


def test_a_microphone_that_gives_nothing_at_all_is_muted(agent: Agent) -> None:
    t, _voice = talk(agent, [bytes(BYTES)] * 400)
    t.start()
    ended(t)
    assert t.view.help == "microphone" and "no sound" in (t.view.problem or "")


def test_a_microphone_that_sends_nothing_between_words_works(agent: Agent) -> None:
    """Some take all noise away: until somebody speaks there is no sound at all."""
    agent.said = [("Open the calculator", "en")]
    agent.on_submit = lambda: agent.task("completed", message="It is open.")
    nothing = bytes(BYTES)
    t, voice = talk(agent, [*[nothing] * 60, *sound(-25, 800), *[nothing] * 30], [nothing] * 400)
    t.start()
    ended(t)
    assert voice.said == ["It is open."]
    assert t.view.problem is None  # it gave sound before, so it is not muted


def test_a_muted_microphone_shows_before_it_gives_up(agent: Agent) -> None:
    t, voice = talk(agent)
    voice.microphone.scripts = [[bytes(BYTES)] * 60]
    t.start()
    until(lambda: "no sound" in (t.view.problem or "").lower())
    assert t.on
    t.end()


def test_it_says_that_it_heard_nobody(agent: Agent) -> None:
    t, _voice = talk(agent)
    t.start()
    ended(t)
    assert "did not hear" in (t.view.problem or "") and t.view.help is None


def test_silence_after_a_task_is_no_problem(agent: Agent) -> None:
    agent.said = [("Open the calculator", "en")]
    agent.on_submit = lambda: agent.task("completed", message="It is open.")
    t, _voice = talk(agent, SENTENCE)
    t.start()
    ended(t)
    assert t.view.problem is None


def test_a_problem_is_said_and_it_listens_again(agent: Agent) -> None:
    agent.problem = TalkError("The AI is busy.")
    t, voice = talk(agent, SENTENCE)
    t.start()
    ended(t)
    assert voice.said == ["The AI is busy."]
    assert voice.microphone.used == 2


def test_quiet_answers(agent: Agent) -> None:
    agent.said = [("Open the calculator", "en")]
    agent.on_submit = lambda: agent.task("completed", message="It is open.")
    t, voice = talk(agent, SENTENCE)
    t.aloud = lambda: False
    t.start()
    ended(t)
    assert voice.said == [] and t.view.reply == "It is open."


def test_starting_twice_is_one_conversation(agent: Agent) -> None:
    t, voice = talk(agent)
    t.start()
    t.start()
    ended(t)
    assert voice.microphone.used == 1


def test_ending_it_at_the_very_start_does_not_leave_it_listening(agent: Agent) -> None:
    t, _ = talk(agent)
    status = agent.status

    def ended_meanwhile() -> dict[str, Any] | None:
        t.end()
        return status()

    agent.status = ended_meanwhile  # type: ignore[method-assign]
    t.start()
    ended(t)
    told = agent.did("voice")
    assert not told or told[-1] == ("voice", "off")


# --- short commands, and words sent early -------------------------------------------


class Listening:
    """A listener that knows one command, and hears it after so many frames of speech."""

    def __init__(self, command: str | None, longest: int = 10**6) -> None:
        self.command_, self.longest = command, longest
        self.loud = 0
        self.asked = 0

    note = None

    def begin(self) -> None: ...
    def end(self) -> None: ...

    def sentence(self) -> Listening:
        self.loud = 0
        return self

    def feed(self, frame: bytes) -> None:
        self.loud += level(frame) > -40

    def command(self) -> str | None:
        self.asked += 1
        return self.command_ if self.loud <= self.longest else None


def speech(*parts: tuple[float, int]) -> list[bytes]:
    return [*sound(-65, 300), *(f for db, ms in parts for f in sound(db, ms))]


def finish(agent: Agent) -> None:
    agent.on_submit = lambda: agent.task("completed", message="Done")


def test_how_long_it_is_quiet() -> None:
    ear = Ear()
    feed(ear, (-65, 1000), (-30, 800))
    assert ear.quiet_ms == 0 and ear.spoke
    feed(ear, (-65, 500))
    assert ear.quiet_ms == 500
    feed(ear, (-30, 50))
    assert ear.quiet_ms == 0


def test_a_command_runs_after_half_a_second(agent: Agent) -> None:
    left: list[int] = []
    t, _voice = talk(agent, SENTENCE, listener=Listening("open facebook"))
    agent.on_submit = lambda: (
        left.append(len(t._microphone.frames)),  # type: ignore[attr-defined, func-returns-value]
        agent.task("completed", message="Done"),
    )
    t.start()
    ended(t)
    assert agent.did("submit") == [("submit", "open facebook", "en")]
    assert not agent.did("transcribe") and agent.did("heard") == [("heard", "here")]
    assert 800 <= left[0] * FRAME_MS <= 900  # of 1400 ms of quiet, 500 to 600 were enough


def test_a_longer_sentence_is_one_task(agent: Agent) -> None:
    finish(agent)
    agent.said = [("Open Facebook and write to Sam", "en")]
    said = speech((-25, 800), (-65, 300), (-25, 800), (-65, 1400))
    t, _voice = talk(agent, said, listener=Listening("open facebook", longest=16))
    t.start()
    ended(t)
    assert agent.did("submit") == [("submit", "Open Facebook and write to Sam", "en")]
    assert agent.did("heard") == [("heard", "online")]


def test_other_words_go_online_early(agent: Agent) -> None:
    finish(agent)
    left: list[int] = []
    t, _voice = talk(agent, SENTENCE, listener=Listening(None))

    def transcribe(sound: bytes) -> tuple[str, str | None]:
        left.append(len(sound))
        return "Write a letter", "en"

    agent.transcribe = transcribe  # type: ignore[method-assign]
    t.start()
    ended(t)
    assert len(left) == 1  # and it holds only half a second of the quiet
    assert left[0] < (300 + 800 + 600) * RATE // 1000 * 2 + 44
    assert agent.did("submit") == [("submit", "Write a letter", "en")]


def test_who_goes_on_talking_is_not_cut_off(agent: Agent) -> None:
    finish(agent)
    said = speech((-25, 800), (-65, 700), (-25, 800), (-65, 1400))
    t, _voice = talk(agent, said, listener=Listening(None))
    second = threading.Event()
    calls: list[int] = []

    def transcribe(sound: bytes) -> tuple[str, str | None]:
        calls.append(len(sound))
        if len(calls) == 1:
            second.wait(3)  # the first answer comes after the second
            return "Open Facebook", "en"
        second.set()
        return "Open Facebook and write to Sam", "en"

    agent.transcribe = transcribe  # type: ignore[method-assign]
    t.start()
    ended(t)
    assert len(calls) == 2 and calls[1] > calls[0]
    assert agent.did("submit") == [("submit", "Open Facebook and write to Sam", "en")]


def test_only_two_early_tries(agent: Agent) -> None:
    finish(agent)
    agent.said = [("one", "en"), ("two", "en"), ("all", "en"), ("too much", "en")]
    pause = [(-25.0, 800), (-65.0, 700)]
    t, _voice = talk(agent, speech(*pause, *pause, *pause, (-25, 800), (-65, 1400)))
    t.start()
    ended(t)
    assert len(agent.did("transcribe")) == 3
    assert agent.did("submit") == [("submit", "all", "en")]


def test_a_door_is_not_sent_early(agent: Agent) -> None:
    t, _voice = talk(agent, speech((-15, 200), (-65, 2000)), listener=Listening("open facebook"))
    t.start()
    ended(t)
    assert not agent.did("transcribe", "submit")


def test_an_early_error_is_said_once(agent: Agent) -> None:
    agent.problem = TalkError("The AI did not answer.")
    t, voice = talk(agent, SENTENCE)
    t.start()
    ended(t)
    assert voice.said == ["The AI did not answer."] and len(agent.did("transcribe")) == 1


def test_stop_during_the_early_try(agent: Agent) -> None:
    t, _voice = talk(agent, SENTENCE)
    waiting, go = threading.Event(), threading.Event()

    def transcribe(_sound: bytes) -> tuple[str, str | None]:
        waiting.set()
        go.wait(3)
        return "Delete everything", "en"

    agent.transcribe = transcribe  # type: ignore[method-assign]
    t.start()
    assert waiting.wait(3)
    agent.now = {**agent.now, "state": "stopped"}
    ended(t)
    go.set()
    until(lambda: not t.running)
    assert not agent.did("submit")
