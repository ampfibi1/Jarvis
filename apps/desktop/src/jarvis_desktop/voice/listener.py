"""Hears short English commands on this PC, in milliseconds and without the internet.

It knows only the commands of simple.py. All else is "[unk]" to it, and goes the usual way
through the online service. It never stops a conversation: if anything goes wrong here,
nothing was heard.
"""

from __future__ import annotations

import json
import logging
import sys
import threading
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any, Protocol

from jarvis_desktop.orchestration.simple import DECOYS
from jarvis_desktop.voice.hearing import RATE

log = logging.getLogger(__name__)

UNKNOWN = "[unk]"


class Engine(Protocol):
    def knows(self, word: str) -> bool: ...
    def recognizer(self, grammar: list[str]) -> Any: ...


def _plain(folder: Path) -> str:
    """Vosk on Windows cannot open a folder with other letters in its name, and many people
    have such a user name. Windows keeps a short name in plain letters beside it."""
    if sys.platform != "win32" or str(folder).isascii():
        return str(folder)
    import ctypes

    short = ctypes.create_unicode_buffer(1024)
    ctypes.windll.kernel32.GetShortPathNameW(str(folder), short, len(short))
    return short.value or str(folder)


class Vosk:
    """The real one."""

    def __init__(self, folder: Path) -> None:
        import vosk

        vosk.SetLogLevel(-1)
        self._vosk = vosk
        self._model = vosk.Model(_plain(folder))

    def knows(self, word: str) -> bool:
        return bool(self._model.vosk_model_find_word(word) >= 0)

    def recognizer(self, grammar: list[str]) -> Any:
        return self._vosk.KaldiRecognizer(self._model, RATE, json.dumps(grammar))


def _parts(word: str, knows: Callable[[str], bool]) -> Iterable[str]:
    """How to say a word the engine does not know: "whats app", "chat g p t", "v l c"."""

    def letters(text: str) -> str | None:
        return " ".join(text) if len(text) <= 4 and not set(text) & set("aeiou'") else None

    if spelled := letters(word):
        yield spelled
        return
    for at in range(3, len(word) - 1):
        first, rest = word[:at], word[at:]
        if knows(first):
            if len(rest) >= 3 and knows(rest):
                yield f"{first} {rest}"
            elif len(rest) >= 2 and (spelled := letters(rest)):
                yield f"{first} {spelled}"


def sayings(phrase: str, knows: Callable[[str], bool]) -> list[str]:
    """The phrase in words the engine knows, in every way that may be; none if it cannot."""
    ways = [""]
    for word in phrase.split():
        said = [word] if knows(word) else list(_parts(word, knows))
        ways = [f"{way} {s}".strip() for way in ways for s in said][:6]
    return ways


class Sentence:
    """One sentence, while it is spoken."""

    def __init__(self, recognizer: Any, book: dict[str, str]) -> None:
        self._recognizer = recognizer
        self._book = book
        self._words: list[str] = []

    def feed(self, frame: bytes) -> None:
        if self._recognizer is not None:
            try:
                if self._recognizer.AcceptWaveform(frame):
                    self._add(self._recognizer.Result(), UNKNOWN)
            except Exception as e:
                self._give_up(e)

    def command(self) -> str | None:
        """The command, if all that was said so far is one."""
        if self._recognizer is None:
            return None
        try:
            self._add(self._recognizer.FinalResult())
        except Exception as e:
            self._give_up(e)
            return None
        return self._book.get(" ".join(self._words))

    def _add(self, result: str, nothing: str = "") -> None:
        """``nothing``: what a part of the sentence counts as that was not written down."""
        self._words += (json.loads(result).get("text") or nothing).split()

    def _give_up(self, e: Exception) -> None:
        log.warning("the listener failed: %s", type(e).__name__)
        self._recognizer = None


class Listener:
    def __init__(self, load: Callable[[], Engine], book: Callable[[], dict[str, str]]) -> None:
        self._load = load
        self._commands = book
        self._lock = threading.Lock()
        self._engine: Engine | None = None
        self._loading: threading.Thread | None = None
        self._failed = False
        self._known: dict[str, str] = {}  # the commands of _heard and _grammar
        self._heard: dict[str, str] = {}
        self._grammar: list[str] = []

    def wake(self) -> threading.Thread | None:
        """Load the engine in the background: it takes seconds on a slow PC."""
        with self._lock:
            if self._engine is None and self._loading is None and not self._failed:
                self._loading = threading.Thread(
                    target=self._wake, name="jarvis-listener", daemon=True
                )
                self._loading.start()
            return self._loading

    def _wake(self) -> None:
        engine: Engine | None = None
        try:
            engine = self._load()
            self._learn(engine)
        except Exception as e:  # MemoryError too: this PC may be small
            log.warning("no listener: %s", type(e).__name__)
            engine = None
        with self._lock:
            self._engine, self._failed, self._loading = engine, engine is None, None

    def sentence(self) -> Sentence | None:
        """For the next sentence. None while the listener is not ready: nobody waits for it."""
        self.wake()
        with self._lock:
            if self._engine is None:
                return None
            try:
                self._learn(self._engine)
                return Sentence(self._engine.recognizer(self._grammar), self._heard)
            except Exception as e:
                log.warning("no listener: %s", type(e).__name__)
                self._failed, self._engine = True, None
                return None

    def rest(self) -> None:
        """Give the memory back until the next conversation."""
        with self._lock:
            self._engine, self._failed, self._known = None, False, {}

    def _learn(self, engine: Engine) -> None:
        book = self._commands()
        if book == self._known:
            return
        heard: dict[str, str] = {}
        known: dict[str, bool] = {}

        def knows(word: str) -> bool:
            if word not in known:
                known[word] = engine.knows(word)
            return known[word]

        split: dict[str, str] = {}
        for phrase, command in book.items():
            for way in sayings(phrase, knows):
                (heard if way == phrase else split).setdefault(way, command)
        decoys = [d for d in DECOYS if all(map(knows, d.split()))]
        self._heard = {**split, **heard}
        for decoy in decoys:
            self._heard.pop(decoy, None)
        self._grammar = [*self._heard, *decoys, UNKNOWN]
        self._known = dict(book)
