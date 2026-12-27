"""The island: what it shows, how it moves and that it can be drawn."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from jarvis_desktop import water
from jarvis_desktop.config import Settings, read_settings_file
from jarvis_desktop.island import (
    LARGE,
    LOOKS,
    RESULT_SECONDS,
    SIDE,
    SMALL,
    TOP,
    Island,
    Mode,
    Spring,
    Stir,
    murmur,
)
from jarvis_desktop.island_art import PACE, PICTURES, Scene, draw
from jarvis_desktop.water_gl import SHADER, Painter


def status(state: str | None = None, **over: Any) -> dict[str, Any]:
    task = None
    if state is not None:
        task = {"task_id": "t1", "state": state, "instruction": "open notes", "steps": []}
        task.update(over.pop("task", {}))
    return {"state": "ready", "active_task": task, "pending_approvals": [], **over}


def test_rests_listens_works_and_shows_how_it_went() -> None:
    ball = Island()
    assert ball.mode(status(), 0) == "idle"
    assert ball.mode(status(voice="listening"), 1) == "listening"
    assert ball.mode(status(voice="thinking"), 2) == "thinking"
    assert ball.mode(status("executing"), 3) == "working"
    ended = status("completed")
    assert ball.mode(ended, 4) == "done"
    assert ball.mode(ended, 4 + RESULT_SECONDS + 0.1) == "idle"


def test_an_old_result_is_not_shown_at_start() -> None:
    assert Island().mode(status("completed"), 0) == "idle"


@pytest.mark.parametrize(
    ("given", "mode"),
    [
        (status("awaiting_approval", pending_approvals=[{}]), "waiting"),
        (status("needs_user_input", task={"question": "Which one?"}), "waiting"),
        (status("paused"), "waiting"),
        (status(control_owner="human"), "control"),
        (status(state=None) | {"state": "stopped"}, "stopped"),
        (None, "stopped"),
    ],
)
def test_other_moments(given: dict[str, Any] | None, mode: str) -> None:
    assert Island().mode(given, 0) == mode


def test_failed_task_and_cancelled_task() -> None:
    for state, mode in (("failed", "failed"), ("cancelled", "idle")):
        ball = Island()
        ball.mode(status("planning"), 0)
        assert ball.mode(status(state), 1) == mode


def test_spring_arrives_and_stays_calm_after_a_late_frame() -> None:
    s = Spring(0)
    s.target = 100
    peak = max(s.step(0.033) for _ in range(90))
    assert s.settled
    assert peak < 112
    s.target = 0
    s.step(5.0)  # the PC was busy
    assert -20 < s.value < 100


def scene(
    mode: Mode, scale: float = 1.0, across: float = LARGE, flow: float = 3.0, lively: float = 0.0
) -> Scene:
    r = across / 2
    return Scene(scale, (SIDE / 2, TOP + r), r, LOOKS[mode], flow, 5.0, lively, lively)


def check_picture(painter: Painter | None) -> None:
    """The same promises with and without the graphics chip."""
    pytest.importorskip("PIL.Image")
    for scale in (1.0, 1.25, 2.0):
        for mode in LOOKS:
            for across in (SMALL, LARGE):
                one = scene(mode, scale, across, lively=1.0)
                picture = draw(painter, one)
                side = round(SIDE * scale)
                assert picture.mode == "RGBa"
                assert picture.size == (side, side)
                # Nothing around the ball: it never touches the edge of its window.
                edge = [(i, k) for i in range(side) for k in (0, side - 1)]
                edge += [(k, i) for i, k in edge]
                assert all(picture.getpixel(at)[3] == 0 for at in edge)
                # Water everywhere in it, and at least as wide as promised. The recording
                # shows another moment, when the edge may be further in.
                x, y = (round(c * scale) for c in one.middle)
                near = round(across * (0.44 if painter else 0.42) * scale)
                row = [picture.getpixel((x + d, y + k)) for d in range(-near, near) for k in (0, 5)]
                assert min(pixel[3] for pixel in row) > 100


def test_a_question_lights_the_edge() -> None:
    pytest.importorskip("PIL.Image")

    def check(painter: Painter | None) -> None:
        def edge(mode: Mode) -> tuple[int, ...]:
            one = scene(mode)
            x, y = one.middle
            pixel: tuple[int, ...] = draw(painter, one).getpixel(
                (round(x - 0.89 * one.radius), round(y))
            )
            return pixel

        assert edge("waiting")[0] > edge("working")[0] + 40
        assert edge("waiting")[0] > edge("waiting")[2]

    check(None)
    with_graphics(check)


def test_the_background_shows_through_and_the_edge_is_never_still() -> None:
    pytest.importorskip("PIL.Image")

    def check(painter: Painter) -> None:
        def shape(clock: float) -> tuple[list[int], float]:
            one = replace(scene("idle"), clock=clock)
            alpha = draw(painter, one).convert("RGBA").getchannel("A")
            x, y = (round(c) for c in one.middle)
            mean = sum(alpha.getpixel((x + d, y)) for d in range(-40, 40)) / 80
            rows = [
                sum(v > 60 for v in alpha.crop((0, k, SIDE, k + 1)).tobytes())
                for k in (20, 40, 100)
            ]
            return rows, mean

        now, later = shape(5.0), shape(6.5)
        assert now[0] != later[0]
        assert 120 < now[1] < 240

    with_graphics(check)


def test_the_mouse_pulls_water_out_and_it_swings_back() -> None:
    stir = Stir()
    assert stir.calm
    stir.move(-0.5, 0)
    assert stir.pull == (0, 0)  # it has only just come
    for i in range(6):
        stir.move(-0.5 + i * 0.2, 0)
        stir.step(0.016)
    assert not stir.calm
    assert stir.pull[0] < -0.1  # the water sticks out to the right
    seen = []
    for _ in range(200):
        stir.step(0.033)
        seen.append(stir.pull[0])
    assert max(seen) > 0.01  # swings to the other side
    assert stir.calm
    assert abs(seen[-1]) < 0.001


def with_graphics(check: Callable[[Painter], None]) -> None:
    try:
        painter = Painter()
    except OSError as e:
        pytest.skip(str(e))
    try:
        check(painter)
    finally:
        painter.close()


def test_draws_the_ball_without_a_graphics_chip() -> None:
    check_picture(None)


def test_draws_the_ball_with_the_graphics_chip() -> None:
    with_graphics(check_picture)


class _Broken:
    """A graphics driver that says all is well and gives a wrong picture. On one laptop the
    ball was a white square."""

    def __init__(self, pixel: bytes) -> None:
        self.pixel, self.closed = pixel, False

    def paint(self, width: int, height: int, *_a: Any) -> bytes:
        return self.pixel * (width * height)

    def close(self) -> None:
        self.closed = True


@pytest.mark.parametrize("pixel", [b"\xff" * 4, b"\x00" * 4, b"\xff\xff\xff\x00"])
def test_a_wrong_picture_from_the_driver_is_never_shown(monkeypatch: Any, pixel: bytes) -> None:
    pytest.importorskip("PIL.Image")
    chips = [_Broken(pixel), _Broken(pixel)]
    left = list(chips)
    monkeypatch.setattr(water, "Painter", lambda: left.pop(0))
    studio = water.Studio()
    for _ in range(3):
        picture = studio.ask(draw, scene("listening", 1.25)).result(10)
        side = picture.width
        assert picture.getpixel((0, 0)) == picture.getpixel((side - 1, side - 1)) == (0,) * 4
        assert picture.getpixel((side // 2, round((TOP + LARGE / 2) * 1.25)))[3] > 100
    assert not left and all(chip.closed for chip in chips)


def test_the_water_has_no_step_the_wrong_way_round() -> None:
    """smoothstep(high, low, x) may be anything: some graphics chips make all of it white."""
    for name in ("water.glsl", "door.glsl"):
        text = SHADER.with_name(name).read_text(encoding="utf-8")
        steps = re.findall(r"smoothstep\((-?[\d.]+), (-?[\d.]+),", text)
        assert steps
        assert all(float(low) < float(high) for low, high in steps)


class _Chip:
    """A graphics chip whose driver goes away after ``good`` pictures."""

    def __init__(self, good: int) -> None:
        self.good, self.closed = good, False

    def paint(self, width: int, height: int, *_a: Any) -> bytes:
        self.good -= 1
        if self.good < 0:
            raise OSError("no picture memory for OpenGL")
        x, y = width // 2, height * (TOP + 38) // SIDE  # a little water in the middle
        picture = bytearray(width * height * 4)
        picture[(y * width + x) * 4 : (y * width + x) * 4 + 4] = bytes((90, 60, 30, 99))
        return bytes(picture)

    def close(self) -> None:
        self.closed = True


def test_the_ball_stays_when_the_graphics_driver_goes_away(monkeypatch: Any) -> None:
    pytest.importorskip("PIL.Image")
    chips = [_Chip(1), _Chip(1), _Chip(0)]
    left = list(chips)
    monkeypatch.setattr(water, "Painter", lambda: left.pop(0))
    studio, one = water.Studio(), scene("idle", 1.0, SMALL)

    def seen() -> bool:
        return bool(studio.ask(draw, one).result(10).getpixel((SIDE // 2 + 9, TOP + 38))[3])

    assert not seen()  # the first chip: its pictures are empty here
    assert not seen()  # it went away; a new start helps
    assert seen()  # that did not help either: the simple ball, for good
    assert seen()
    assert not left and all(chip.closed for chip in chips)


def test_the_recording_goes_round_without_a_jump() -> None:
    chops = pytest.importorskip("PIL.ImageChops")

    def shot(turn: float) -> Any:
        one = replace(scene("idle", across=LARGE), clock=turn / (0.7 * PACE), flow=0.0)
        return draw(None, one).convert("RGBA")

    def change(a: Any, b: Any) -> int:
        return sum(i * n for i, n in enumerate(chops.difference(a, b).convert("L").histogram()))

    usual = max(change(shot(n), shot(n + 1)) for n in range(4, 20))
    assert usual > 0
    assert change(shot(PICTURES - 1), shot(PICTURES)) < 2 * usual


def test_the_app_draws_the_same_water() -> None:
    copy = Path(__file__).parents[2] / "mobile/src/ui/water/shader.ts"
    # Different? Run: python scripts/sync_water.py
    assert SHADER.read_text(encoding="utf-8") in copy.read_text(encoding="utf-8")


def test_settings() -> None:
    assert Settings.from_env({}, settings_file=False).island is True
    assert Settings.from_env({"JARVIS_ISLAND": "false"}, settings_file=False).island is False


def test_a_place_saved_by_an_older_version_does_no_harm(tmp_path: Path) -> None:
    file = tmp_path / "settings.env"
    file.write_text("JARVIS_ISLAND=true\nJARVIS_ISLAND_PLACE=0.200\n", encoding="utf-8")
    assert read_settings_file(file)["JARVIS_ISLAND"] == "true"


def test_a_stop_a_question_or_a_running_step_matters_more_than_a_voice() -> None:
    assert Island().mode(status(voice="listening") | {"state": "stopped"}, 0) == "stopped"
    assert Island().mode(status("needs_user_input", voice="listening"), 0) == "waiting"
    assert Island().mode(status("executing", voice="listening"), 0) == "working"
    assert all(0 < murmur(t / 7) < 1.1 for t in range(500))


@pytest.mark.parametrize("colour", ["white", "black"])
def test_a_ball_in_one_colour_is_not_taken_for_water(colour: str) -> None:
    from PIL import Image, ImageDraw

    from jarvis_desktop.island_art import one_colour

    white = Image.new("RGBA", (100, 100))
    ImageDraw.Draw(white).ellipse((20, 20, 80, 80), fill=colour)
    assert one_colour(white.convert("RGBa"))
    for mode in LOOKS:
        assert not one_colour(draw(None, Scene(1.5, (44, 44), 30, LOOKS[mode], 3.0, 5.0)))


def test_at_rest_a_slow_computer_keeps_most_of_its_time(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without a graphics chip one picture can take a third of a second of the processor."""
    studio, clock = water.Studio(), iter([0.0, 0.01, 1.0, 1.3, 2.0, 9.0])
    monkeypatch.setattr(water, "time", SimpleNamespace(perf_counter=lambda: next(clock)))
    monkeypatch.setattr(studio, "_open", lambda: None)
    assert studio.at_rest(60) == 60
    waits = []
    for _ in range(3):
        studio.ask(lambda _painter: None).result(10)
        waits.append(studio.at_rest(60))
    assert waits == [60, 1200, 2000]
