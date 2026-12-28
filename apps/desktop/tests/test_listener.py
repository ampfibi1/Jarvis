"""The English listener and its file, with a made-up engine and a made-up server."""

from __future__ import annotations

import hashlib
import io
import json
import threading
import time
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

from jarvis_desktop.orchestration.simple import DECOYS
from jarvis_desktop.voice import listener_file
from jarvis_desktop.voice.listener import Listener, Sentence, _plain, sayings
from jarvis_desktop.voice.listener_file import ListenerFileError, fetch, folder

FRAME = bytes(1600)
BOOK = {
    "open facebook": "open facebook",
    "open whatsapp": "open whatsapp",
    "open chatgpt": "open chatgpt",
    "scroll down": "scroll down",
}
_WORDS = "open face book facebook what whats app sapp chat g p t v l c scroll down mail the"
WORDS = frozenset(_WORDS.split(" "))


class Engine:
    """Plays Vosk: every frame ends a part, with the next of the prepared words."""

    def __init__(self, *parts: str, last: str = "") -> None:
        self.parts, self.last = list(parts), last
        self.grammars: list[list[str]] = []
        self.loads = 0

    def __call__(self) -> Engine:
        self.loads += 1
        return self

    def knows(self, word: str) -> bool:
        return word in WORDS

    def recognizer(self, grammar: list[str]) -> Engine:
        self.grammars.append(grammar)
        return self

    def AcceptWaveform(self, frame: bytes) -> bool:
        return bool(self.parts)

    def Result(self) -> str:
        return json.dumps({"text": self.parts.pop(0)})

    def FinalResult(self) -> str:
        text, self.last = self.last, ""
        return json.dumps({"text": text})


def begin(listener: Listener) -> Sentence | None:
    """The next sentence, once the engine is loaded."""
    if (loading := listener.wake()) is not None:
        loading.join(5)
    return listener.sentence()


def heard(*parts: str) -> str | None:
    sentence = begin(Listener(Engine(*parts), lambda: BOOK))
    assert sentence is not None
    for _ in parts:
        sentence.feed(FRAME)
    return sentence.command()


def test_a_whole_command_counts() -> None:
    assert heard("open facebook") == "open facebook"
    assert heard("open whats app") == "open whatsapp"
    assert heard("open", "facebook") == "open facebook"  # with a short pause
    engine = Engine(last="scroll down")  # nothing has ended a part yet
    sentence = begin(Listener(engine, lambda: BOOK))
    assert sentence is not None
    sentence.feed(FRAME)
    assert sentence.command() == "scroll down"


@pytest.mark.parametrize(
    "words", ["", "[unk]", "open [unk]", "open facebook [unk]", "open the mail", "facebook"]
)
def test_everything_else_does_not(words: str) -> None:
    assert heard(words) is None


def test_the_end_of_a_longer_sentence_is_no_command() -> None:
    """ "I told Sam to", a pause, "open facebook"."""
    sentence = begin(Listener(Engine("[unk]", "open facebook"), lambda: BOOK))
    assert sentence is not None
    for _ in range(2):
        sentence.feed(FRAME)
        assert sentence.command() is None


def test_words_it_could_not_write_down_are_no_silence() -> None:
    """ "I told Sam to ... open facebook", if the engine has nothing for the first half."""
    s = begin(Listener(Engine("", last="open facebook"), lambda: BOOK))
    assert s is not None
    s.feed(b"")
    assert s.command() is None


def test_words_the_engine_does_not_know_are_split() -> None:
    def knows(word: str) -> bool:
        return word in WORDS

    assert sayings("open facebook", knows) == ["open facebook"]
    assert "open whats app" in sayings("open whatsapp", knows)
    assert sayings("open chatgpt", knows) == ["open chat g p t"]
    assert sayings("open vlc", knows) == ["open v l c"]
    assert sayings("open krita", knows) == []  # cannot be heard: the online way knows it


def test_the_engine_gets_only_words_it_knows() -> None:
    engine = Engine()
    begin(Listener(engine, lambda: {**BOOK, "open krita": "open krita"}))
    grammar = engine.grammars[0]
    assert "[unk]" in grammar and "open the mail" in grammar and "open facebook" in grammar
    assert not any("krita" in g for g in grammar)
    assert all(w in WORDS for g in grammar for w in g.split() if g != "[unk]")
    assert not set(DECOYS) & set(BOOK)


def test_new_names_are_heard_in_the_next_sentence() -> None:
    book = dict(BOOK)
    engine = Engine()
    listener = Listener(engine, lambda: book)
    begin(listener)
    book["open book"] = "open book"
    begin(listener)
    assert "open book" in engine.grammars[1]
    assert engine.loads == 1


def test_it_never_stops_the_conversation() -> None:
    tries = []

    def fails() -> Any:
        tries.append(1)
        raise MemoryError

    listener = Listener(fails, lambda: BOOK)
    assert begin(listener) is None
    assert begin(listener) is None
    assert len(tries) == 1  # not again in every sentence
    listener.rest()
    begin(listener)
    assert len(tries) == 2  # but in the next conversation

    class Broken(Engine):
        def AcceptWaveform(self, frame: bytes) -> bool:
            raise RuntimeError

    sentence = begin(Listener(Broken(last="open facebook"), lambda: BOOK))
    assert sentence is not None
    sentence.feed(FRAME)
    assert sentence.command() is None


def test_nobody_waits_for_a_slow_pc() -> None:
    slow = threading.Event()

    def load() -> Engine:
        slow.wait(5)
        return Engine(last="open facebook")

    listener = Listener(load, lambda: BOOK)
    start = time.monotonic()
    assert listener.sentence() is None
    assert time.monotonic() - start < 0.5
    slow.set()
    assert begin(listener) is not None


def test_a_folder_in_bangla_letters(tmp_path: Path) -> None:
    where = tmp_path / "ফাতেমা"
    where.mkdir()
    plain = _plain(where)
    assert plain == str(where) or (plain.isascii() and Path(plain).samefile(where))
    assert _plain(tmp_path / "gone ফ") == str(tmp_path / "gone ফ")


def test_rest_gives_the_memory_back() -> None:
    engine = Engine()
    listener = Listener(engine, lambda: BOOK)
    begin(listener)
    listener.rest()
    begin(listener)
    assert engine.loads == 2


# --- its file -----------------------------------------------------------------------

NAME = listener_file.NAME


def packed(files: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return out.getvalue()


GOOD = packed({f"{NAME}/am/final.mdl": b"model", f"{NAME}/conf/model.conf": b"conf"})


@pytest.fixture
def offer(monkeypatch: pytest.MonkeyPatch) -> Callable[..., httpx.MockTransport]:
    def make(
        content: bytes, wanted: bytes | None = None, answer: httpx.Response | None = None
    ) -> httpx.MockTransport:
        right = content if wanted is None else wanted
        monkeypatch.setattr(listener_file, "SIZE", len(right))
        monkeypatch.setattr(listener_file, "SHA256", hashlib.sha256(right).hexdigest())
        return httpx.MockTransport(lambda _r: answer or httpx.Response(200, content=content))

    return make


def test_the_right_file_is_unpacked(tmp_path: Path, offer: Any) -> None:
    assert folder(tmp_path) is None
    where = fetch(tmp_path, offer(GOOD))
    assert folder(tmp_path) == where
    assert (where / "am" / "final.mdl").read_bytes() == b"model"
    assert [p.name for p in tmp_path.iterdir()] == ["listener"]


def test_a_wrong_file_is_refused_and_leaves_nothing(tmp_path: Path, offer: Any) -> None:
    moved = httpx.Response(302, headers={"location": "https://evil.example/x.zip"})
    for transport in (
        offer(GOOD[:-1] + b"x", GOOD),
        offer(GOOD[:-9], GOOD),
        offer(GOOD + b"more", GOOD),
        offer(GOOD, answer=moved),
        offer(GOOD, answer=httpx.Response(500)),
        offer(packed({f"{NAME}/../../evil": b"x"})),
        offer(packed({f"{NAME}/ok": b"x", "other/evil": b"x"})),
        offer(packed({f"{NAME}/C:evil": b"x"})),
        offer(b"not a zip"),
    ):
        with pytest.raises(ListenerFileError):
            fetch(tmp_path, transport)
        assert folder(tmp_path) is None
        assert list(tmp_path.iterdir()) == []
    fetch(tmp_path, offer(GOOD))  # and a later try works
    assert folder(tmp_path) is not None


def test_a_zip_that_grows_too_large_is_refused(
    tmp_path: Path, offer: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(listener_file, "LARGEST", 1000)
    with pytest.raises(ListenerFileError):
        fetch(tmp_path, offer(packed({f"{NAME}/big": bytes(5000)})))
    assert list(tmp_path.iterdir()) == []


def test_what_a_broken_off_try_left_behind_is_removed(tmp_path: Path, offer: Any) -> None:
    (tmp_path / "listener-part-old").mkdir()
    fetch(tmp_path, offer(GOOD))
    assert [p.name for p in tmp_path.iterdir()] == ["listener"]
