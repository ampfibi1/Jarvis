"""When the English listener of this PC is fetched, used and let go."""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from test_controller import agent  # noqa: F401 - a real agent in a thread
from test_listener import Engine
from test_voice import SENTENCE, Agent, ended, finish, sound, talk

from jarvis_desktop.config import Settings
from jarvis_desktop.controller import Controller
from jarvis_desktop.languages import use
from jarvis_desktop.note import note_for
from jarvis_desktop.security.catalog import build_catalog
from jarvis_desktop.voice.listener_file import ListenerFileError
from jarvis_desktop.voice.pc_listener import GETTING, PcListener
from jarvis_desktop.voice.talk import View


def until(check: Callable[[], Any], seconds: float = 5) -> None:
    end = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < end
        time.sleep(0.002)


class Later:
    """A timer that rings when the test says so."""

    def __init__(self) -> None:
        self.waiting: list[Callable[[], None]] = []

    def __call__(self, _seconds: float, ring: Callable[[], None]) -> Callable[[], None]:
        self.waiting.append(ring)
        return lambda: self.waiting.remove(ring) if ring in self.waiting else None


class House:
    """The listener with a made-up file, engine and clock."""

    def __init__(self, tmp_path: Path, there: bool = True, language: str = "en") -> None:
        self.language, self.there = language, there
        self.fetched = self.loaded = 0
        self.go, self.fails = threading.Event(), False
        self.go.set()
        self.later = Later()

        def fetch(_data_dir: Path) -> Path:
            self.fetched += 1
            self.go.wait(3)
            if self.fails:
                raise ListenerFileError("no internet")
            self.there = True
            return tmp_path

        def load(_folder: Path) -> Any:
            self.loaded += 1
            return Engine()

        self.listener = PcListener(
            tmp_path,
            language=lambda: self.language,
            book=lambda: {"open facebook": "open facebook"},
            folder=lambda _d: tmp_path if self.there else None,
            fetch=fetch,
            load=load,
            later=self.later,
        )


@pytest.mark.parametrize("language", ["", "en", "en-GB"])
def test_it_is_for_english(tmp_path, language) -> None:
    house = House(tmp_path, language=language)
    house.listener.begin()
    until(house.listener.sentence)


@pytest.mark.parametrize("language", ["es", "ar", "hi"])
def test_it_is_not_for_other_languages(tmp_path, language) -> None:
    house = House(tmp_path, there=False, language=language)
    house.listener.begin()
    time.sleep(0.02)
    assert house.listener.sentence() is None and house.listener.note is None
    assert house.fetched == house.loaded == 0


def test_the_file_is_fetched_once_in_the_background(tmp_path) -> None:
    house = House(tmp_path, there=False)
    house.go.clear()
    house.listener.begin()  # does not wait
    until(lambda: house.fetched)
    assert house.listener.note == GETTING and house.listener.sentence() is None
    house.listener.end()
    house.listener.begin()  # a second conversation while it is still on its way
    house.go.set()
    until(lambda: house.listener.note is None)
    until(house.listener.sentence)
    assert house.fetched == 1


def test_no_internet_no_fuss(tmp_path) -> None:
    house = House(tmp_path, there=False)
    house.fails = True
    house.listener.begin()
    until(lambda: house.fetched and house.listener.note is None)
    assert house.listener.sentence() is None
    house.listener.end()
    house.fails = False
    house.listener.begin()  # and the next conversation tries again
    until(house.listener.sentence)
    assert house.fetched == 2


def test_it_is_let_go_after_five_minutes(tmp_path) -> None:
    house = House(tmp_path)
    house.listener.begin()
    until(house.listener.sentence)
    house.listener.end()
    house.listener.begin()  # soon enough: it stays
    assert not house.later.waiting and house.listener.sentence()
    house.listener.end()
    house.later.waiting.pop()()
    assert house.loaded == 1
    house.listener.begin()
    until(house.listener.sentence)
    assert house.loaded == 2


class Slow:
    """Ready only when the person has begun to speak already."""

    note = None

    def __init__(self, after: int) -> None:
        self.after, self.asked, self.frames = after, 0, 0

    def begin(self) -> None: ...
    def end(self) -> None: ...

    def sentence(self) -> Any:
        self.asked += 1
        return self if self.asked > self.after else None

    def feed(self, _frame: bytes) -> None:
        self.frames += 1

    def command(self) -> str:
        return "open facebook"


def test_a_listener_that_is_ready_late_hears_the_beginning_too() -> None:
    a = Agent()
    finish(a)
    slow = Slow(after=9)
    t, _voice = talk(a, SENTENCE, listener=slow)
    t.start()
    ended(t)
    assert a.did("submit") == [("submit", "open facebook", "en")]
    assert slow.frames >= (800 + 500) // 50  # not one frame of the sentence is missing


def test_the_conversation_tells_it_when_it_begins_and_ends() -> None:
    told: list[str] = []

    class Tells(Slow):
        def begin(self) -> None:
            told.append("begin")

        def end(self) -> None:
            told.append("end")

    t, _voice = talk(Agent(), sound(-65, 15_500), listener=Tells(0))
    t.start()
    ended(t)
    until(lambda: told == ["begin", "end"])


def test_the_note_is_small_and_never_hides_a_problem() -> None:
    use("en")
    listening = note_for(View("listening", note=GETTING), None)
    assert listening is not None and listening.small == (GETTING,)
    problem = note_for(View("listening", note=GETTING, problem="No sound"), None)
    assert problem is not None and problem.text == "No sound" and not problem.small


def test_the_note_comes_and_goes_while_it_listens() -> None:
    class Getting(Slow):
        note: str | None = GETTING  # type: ignore[assignment]

    getting = Getting(10**6)
    t, _voice = talk(Agent(), listener=getting)
    t.start()
    until(lambda: t.view.note == GETTING)
    getting.note = None
    until(lambda: t.view.note is None)
    t.end()


def test_the_log_has_no_words(agent) -> None:  # noqa: F811
    c, runtime = agent
    c.talk()._agent.heard("here", 512)
    lines = [json.loads(x) for x in runtime.audit.path.read_text(encoding="utf-8").splitlines()]
    (line,) = [x for x in lines if x["event"] == "heard"]
    assert set(line) == {"ts", "event", "where", "ms"}


def test_the_controller_gives_it_the_names_of_this_pc(agent) -> None:  # noqa: F811
    c, runtime = agent
    runtime.ctx.catalog = build_catalog([("Blender", "blender-id", "")])  # on any system
    assert set(c.listener()._book()) >= {f"open {n}" for n in ("facebook", "youtube", "blender")}
    assert c.listener() is c.listener()


def test_without_an_agent_here_there_is_no_listener(tmp_path) -> None:
    assert Controller(Settings(data_dir=tmp_path)).listener() is None


def test_a_download_that_ends_after_the_conversation_loads_nothing(tmp_path) -> None:
    house = House(tmp_path, there=False)
    house.go.clear()
    house.listener.begin()
    house.listener.end()
    house.go.set()
    end = time.monotonic() + 3
    while house.listener._fetching and time.monotonic() < end:
        time.sleep(0.01)
    time.sleep(0.05)
    assert (house.fetched, house.loaded) == (1, 0)
