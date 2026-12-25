"""The water always ends with a window or a ball, whatever happens on the way.

Nothing appears on the screen: Windows is told nothing, and the pictures are not drawn.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from concurrent.futures import Future
from typing import Any

import pytest

if sys.platform != "win32":
    pytest.skip("Windows only", allow_module_level=True)

from jarvis_desktop import water_door
from jarvis_desktop.door import LENGTH, SWAP, Box
from jarvis_desktop.island import LOOKS
from jarvis_desktop.water_door import WaterDoor


class Root:
    """The JARVIS window and its clock."""

    def __init__(self) -> None:
        self.shown = False
        self.later: list[Callable[[], None]] = []

    def deiconify(self) -> None:
        self.shown = True

    def withdraw(self) -> None:
        self.shown = False

    def after(self, _ms: int, call: Callable[[], None]) -> str:
        self.later.append(call)
        return "job"

    def after_cancel(self, _job: str) -> None:
        self.later.clear()

    def wm_frame(self) -> str:
        return "0x10"

    def update_idletasks(self) -> None: ...
    def focus_force(self) -> None: ...


class Ball:
    scale, place, home, water = 1.0, (960, 44, 38), (960, 44, 38), (LOOKS["idle"], 1.0, 1.0)

    def __init__(self) -> None:
        self.here = self.works = True

    def leave(self) -> None:
        self.here = False

    def arrive(self, _flow: float, _clock: float, drawn: Callable[[], None]) -> None:
        self.here = True
        drawn()


class Studio:
    """Every picture is ready at once; ``fails`` from that one on."""

    def __init__(self) -> None:
        self.count, self.fails, self.chip = 0, 10**9, True
        self.hangs, self.no_chip = 10**9, False
        self.late: list[Future[Any]] = []

    def ask(self, _draw: Any, *_how: Any) -> Future[Any]:
        self.count += 1
        ready: Future[Any] = Future()
        if self.count >= self.hangs:
            self.late.append(ready)
        elif self.count >= self.fails:
            ready.set_exception(OSError("the graphics driver went away"))
        else:
            ready.set_result((0, 0, 10, 10) if self.chip else None)
        return ready


class Top:
    def withdraw(self) -> None: ...
    def deiconify(self) -> None: ...
    def geometry(self, _where: str) -> None: ...


@pytest.fixture
def studio(monkeypatch: pytest.MonkeyPatch) -> Studio:
    drawn, clock = Studio(), iter(i * 0.016 for i in range(100_000))
    monkeypatch.setattr(water_door, "door_studio", lambda: drawn)
    monkeypatch.setattr(water_door.time, "monotonic", lambda: next(clock))
    return drawn


@pytest.fixture
def door(monkeypatch: pytest.MonkeyPatch, studio: Studio) -> WaterDoor:
    cloak: dict[int, bool] = {}

    class Quiet:
        def __getattr__(self, _name: str) -> Any:
            return lambda *_a: 0

    monkeypatch.setattr(water_door, "_user32", Quiet())
    monkeypatch.setattr(water_door, "_set", lambda _w, what, on: cloak.update({what: on}))
    made = WaterDoor.__new__(WaterDoor)
    monkeypatch.setattr(made, "_box", lambda: Box(420, 184, 1080, 712), raising=False)
    for name, value in {
        "_root": Root(),
        "_island": Ball(),
        "way": None,
        "_canvas": None,
        "_picture": None,
        "_through_until": 0.0,
        "_is_through": False,
        "_job": None,
        "_late": None,
        "_asked": 0.0,
        "top": Top(),
        "hwnd": 1,
        "cloak": cloak,
    }.items():
        setattr(made, name, value)
    return made


def run(door: WaterDoor, steps: int = 10_000) -> None:
    later = door._root.later  # type: ignore[attr-defined]
    while later and steps:
        later.pop(0)()
        steps -= 1


def usable(door: Any) -> bool:
    """The window is there and can be seen, and no water is left."""
    return (
        door._root.shown
        and not door.cloak[water_door._CLOAK]
        and not door.cloak[water_door._NO_TRANSITIONS]
        and door.way is None
        and door._canvas is None
    )


def resting(door: Any) -> bool:
    return not door._root.shown and door._island.here and door.way is None and not door._canvas


def test_opens_and_closes(door: Any) -> None:
    done: list[str] = []
    door.open(lambda: done.append("open"))
    assert door._root.shown and door.cloak[water_door._CLOAK]  # ready, but not seen yet
    run(door)
    assert usable(door) and not door._island.here
    door.close(lambda: done.append("close"))
    run(door)
    assert resting(door)
    assert done == ["open", "close"]


@pytest.mark.parametrize("steps", [1, 10, 30, 50, 70])
def test_a_change_of_mind_at_any_moment(door: Any, steps: int) -> None:
    door.open(lambda: None)
    run(door, steps)
    door.close(lambda: None)
    run(door, steps)
    door.open(lambda: None)
    run(door)
    assert usable(door)
    door.close(lambda: None)
    run(door)
    assert resting(door)


@pytest.mark.parametrize("fails", [1, 2, 30, 60])
def test_a_broken_graphics_driver_never_leaves_it_under_water(
    door: Any, studio: Studio, fails: int
) -> None:
    studio.fails = fails
    door.open(lambda: None)
    run(door)
    assert usable(door)
    studio.count = 0
    door.close(lambda: None)
    run(door)
    assert resting(door)


@pytest.mark.parametrize("hangs", [1, 10, 30])
def test_a_driver_that_hangs_does_not_keep_the_window(
    door: Any, studio: Studio, monkeypatch: pytest.MonkeyPatch, hangs: int
) -> None:
    closed: list[bool] = []
    close = water_door._Canvas.close

    def closes(canvas: Any) -> None:
        closed.append(True)
        close(canvas)

    monkeypatch.setattr(water_door._Canvas, "close", closes)
    monkeypatch.setattr(water_door, "animations_on", lambda: True)
    monkeypatch.setattr(water_door, "studio", lambda: studio)
    studio.hangs = hangs
    assert door.possible()
    door.open(lambda: None)
    run(door)
    assert usable(door) and not closed  # the driver may still write into that memory
    assert not door.possible()
    studio.late[0].set_result((0, 0, 10, 10))
    assert closed == [True] and door.possible()


def test_no_water_between_when_the_ball_has_none(
    door: Any, studio: Studio, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same driver draws both; what is wrong in the ball would fill the screen here."""
    monkeypatch.setattr(water_door, "animations_on", lambda: True)
    monkeypatch.setattr(water_door, "studio", lambda: studio)
    studio.no_chip = True
    assert not door.possible()
    studio.no_chip, door._island.works = False, False
    assert not door.possible()


def test_without_a_graphics_chip_the_window_just_opens(door: Any, studio: Studio) -> None:
    studio.chip = False
    door.open(lambda: None)
    run(door)
    assert usable(door) and studio.count == 1


def test_it_takes_about_a_second() -> None:
    assert all(0.9 < LENGTH[way] < 1.4 and SWAP[way] < LENGTH[way] for way in LENGTH)
