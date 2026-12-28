"""The real English listener, with sentences spoken by the voices of Windows into files.

Nothing is played and no microphone is used. Set JARVIS_LISTENER_MODEL to the folder of the
listener (see voice/listener_file.py) to enable it.
"""

from __future__ import annotations

import array
import os
import random
import socket
import statistics
import sys
import threading
import time
import wave
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from jarvis_desktop.orchestration.instant import match, names
from jarvis_desktop.orchestration.simple import spoken
from jarvis_desktop.voice.hearing import BYTES, RATE, level
from jarvis_desktop.voice.listener import Listener, Vosk

MODEL = os.environ.get("JARVIS_LISTENER_MODEL", "")
pytestmark = pytest.mark.skipif(
    sys.platform != "win32" or not MODEL, reason="needs the listener and the voices of Windows"
)

APPS = {"calculator", "notepad", "chrome", "vivaldi", "spotify", "settings", "edge"}
COMMANDS = {
    **{f"open {n}": f"open {n}" for n in ("facebook", "youtube", "gmail", "whatsapp")},
    **{f"open {n}": f"open {n}" for n in ("instagram", "google", "github", "netflix")},
    **{f"open {n}": f"open {n}" for n in ("linkedin", "calculator", "notepad", "chrome")},
    **{f"open {n}": f"open {n}" for n in ("vivaldi", "spotify", "settings")},
    "open Chat GPT": "open chatgpt",
    "scroll down": "scroll down",
    "next tab": "next tab",
}
ORDINARY = (
    "open facebook and write to sam",
    "open youtube and search for cooking videos",
    "open my report from yesterday",
    "what is the weather today",
    "write an email to my teacher",
    "open the second message",
    "I was talking about facebook yesterday",
    "how do I open a bank account",
    "play some music on youtube",
    "remind me to open the door",
    "don't open facebook",
    "he will open google tomorrow",
)
CLOSE = ("open the mail", "open face", "open new tube", "open the book")


class Voices:
    """Writes what the first two English voices of this PC say into files."""

    def __init__(self, folder: Path) -> None:
        import comtypes.client

        self._new = lambda name: comtypes.client.CreateObject(name, dynamic=True)
        self._folder = folder
        self._voice = self._new("SAPI.SpVoice")
        found = self._voice.GetVoices("Language=409")
        self.all = [found.Item(i) for i in range(min(2, found.Count))]
        assert len(self.all) == 2, "this PC has too few English voices"
        rng = random.Random(1)  # noqa: S311 - always the same noise
        self._noise = array.array("h", (int(rng.gauss(0, 20)) for _ in range(RATE)))

    def say(self, text: str, voice: Any) -> bytes:
        file = self._folder / f"{time.monotonic_ns()}.wav"
        out = self._new("SAPI.SpFileStream")
        out.Format.Type = 18  # 16 kHz, 16 bit, mono
        out.Open(str(file), 3, False)
        self._voice.Voice, self._voice.AudioOutputStream = voice, out
        self._voice.Speak(text)
        out.Close()
        with wave.open(str(file)) as w:
            assert w.getframerate() == RATE
            loud = array.array("h", w.readframes(w.getnframes()))
        noise = self._noise
        for i, x in enumerate(loud):
            loud[i] = max(-32768, min(32767, x + noise[i % RATE]))
        return loud.tobytes()

    def quiet(self) -> bytes:
        return self._noise[: BYTES // 2].tobytes()


@pytest.fixture(scope="module")
def voices(tmp_path_factory: pytest.TempPathFactory) -> Voices:
    return Voices(tmp_path_factory.mktemp("said"))


@pytest.fixture(scope="module")
def listener() -> Listener:
    book = spoken(names(APPS, ["edge"], None, {a: a.title() for a in APPS}))
    it = Listener(lambda: Vosk(Path(MODEL)), lambda: book)
    loading = it.wake()
    assert loading is not None
    loading.join(60)
    return it


def heard(listener: Listener, sound: bytes) -> str | None:
    sentence = listener.sentence()
    assert sentence is not None, "the listener did not load"
    sound += bytes(RATE // 2 * 2)
    for i in range(0, len(sound), BYTES):
        sentence.feed(sound[i : i + BYTES])
    return sentence.command()


def test_commands_are_understood(voices: Voices, listener: Listener) -> None:
    def does(command: str | None) -> Any:
        what = match(command or "", APPS, ["edge"])
        return what and (what.tool, what.args)

    wrong = [
        (said, got)
        for voice in voices.all
        for said, command in COMMANDS.items()
        if does(got := heard(listener, voices.say(said, voice))) != does(command)
    ]
    assert len(wrong) <= 2, wrong
    assert all(got is None for _, got in wrong), f"did something else: {wrong}"


def test_everything_else_is_left_to_the_online_service(voices: Voices, listener: Listener) -> None:
    did = [
        (said, got)
        for voice in voices.all
        for said in (*ORDINARY, *CLOSE)
        if (got := heard(listener, voices.say(said, voice)))
    ]
    assert not did


asked: list[float] = []  # when the online service was needed


def test_the_end_of_a_sentence_with_a_pause_is_no_command(
    voices: Voices, listener: Listener
) -> None:
    did = []
    for voice in voices.all:
        for first in ("I told Sam to", "yesterday I wanted to"):
            for pause in (4, 8):  # shorter than what ends a sentence
                sound = voices.say(first, voice) + voices.quiet() * pause
                got = heard(listener, sound + voices.say("open facebook", voice))
                if got:
                    did.append((first, pause, got))
    assert not did


@pytest.fixture
def jarvis(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    """The real program with a pretend desktop, and an AI that understands nothing."""
    from jarvis_desktop.ai.fake import ScriptedProvider
    from jarvis_desktop.ai.models import Transcript
    from jarvis_desktop.config import Settings
    from jarvis_desktop.controller import Controller
    from jarvis_desktop.runtime import Runtime

    class Deaf(ScriptedProvider):
        async def transcribe(self, *_a: Any, **_k: Any) -> Transcript:
            asked.append(time.monotonic())
            return Transcript(text="", language="en")

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    settings = Settings(data_dir=tmp_path, port=port, relay="", direct=False)
    monkeypatch.setattr("jarvis_desktop.security.secrets.get_api_keys", dict)
    runtime = Runtime(settings, use_fake=True)
    ai = Deaf()
    runtime.provider = ai
    runtime.state.provider_factory = lambda: ai
    runtime.adapter.browser = "msedge.exe"
    thread = threading.Thread(target=runtime.run, daemon=True)
    thread.start()
    controller = Controller(settings, runtime)
    end = time.monotonic() + 20
    while controller.status() is None and time.monotonic() < end:
        time.sleep(0.05)
    yield controller
    runtime.request_exit()
    thread.join(10)


def test_one_second(voices: Voices, jarvis: Any) -> None:
    """From the last word to the opened page, at the speed of real speech."""
    from jarvis_desktop.voice.pc_listener import PcListener
    from jarvis_desktop.voice.talk import Talk

    state = jarvis.runtime.state
    adapter = jarvis.runtime.adapter
    opened: list[float] = []
    open_page = adapter.open_page

    def watched(url: str) -> Any:
        opened.append(time.monotonic())
        return open_page(url)

    adapter.open_page = watched
    waiting = [voices.say(f"open {site}", voices.all[0]) for site in ("facebook", "youtube")]
    waiting += [voices.say("open gmail", voices.all[1])]
    spoken_until: list[float] = []

    class Microphone:
        """Gives each sound when it would be spoken."""

        def __enter__(self) -> Microphone:
            self.sounds = [voices.quiet() for _ in range(8)]
            self.last = -1
            if waiting:
                words = waiting.pop(0)
                parts = [words[i : i + BYTES] for i in range(0, len(words) - BYTES, BYTES)]
                self.last = 8 + max(i for i, x in enumerate(parts) if level(x) > -45)
                self.sounds += parts
            else:
                talk.end()
            self.n, self.start = 0, time.monotonic()
            return self

        def __exit__(self, *_: Any) -> None:
            pass

        def read(self) -> bytes:
            due = self.start + (self.n + 1) * 0.05
            time.sleep(max(0.0, due - time.monotonic()))
            if self.n == self.last:
                spoken_until.append(due)
            self.n += 1
            return self.sounds[self.n - 1] if self.n <= len(self.sounds) else voices.quiet()

    ears = PcListener(
        jarvis.settings.data_dir,
        lambda: "en",
        lambda: spoken(state.tasks.simple_names()),
        folder=lambda _dir: Path(MODEL),
    )
    ears.begin()  # as after an earlier sentence: the very first may still go online
    loading = ears._listener.wake()
    if loading is not None:
        loading.join(60)
    talk = Talk(jarvis.talk()._agent, Microphone, lambda *_: None, lambda: False, ears)
    talk.start()
    end = time.monotonic() + 25
    while talk.on and time.monotonic() < end:
        time.sleep(0.05)
    while len(opened) < 3 and time.monotonic() < end:
        time.sleep(0.05)
    print("asked online:", asked, "last words at", spoken_until, "opened at", opened)
    assert len(opened) == len(spoken_until) == 3
    took = [done - last for last, done in zip(spoken_until, opened, strict=True)]
    print("seconds from the last word:", [round(t, 2) for t in took])
    assert statistics.median(took) <= 1.0, took
