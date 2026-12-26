"""The ball becomes the window and the window the ball: every moment has the right shape."""

from __future__ import annotations

import ctypes
from dataclasses import replace
from itertools import pairwise

import pytest

from jarvis_desktop import door
from jarvis_desktop.door import LENGTH, SWAP, Ball, Box, Way, around, shape
from jarvis_desktop.island import LARGE, LOOKS
from jarvis_desktop.water_gl import Painter

BALL, BOX = Ball(960, 44, 38), Box(420, 184, 1080, 712, 10)
MIDDLE = (960, 540)


def times(way: Way, n: int = 200) -> list[float]:
    return [LENGTH[way] * i / n for i in range(n + 1)]


def ends(way: Way) -> tuple[door.Shape, door.Shape]:
    return shape(way, 0, BALL, BOX), shape(way, LENGTH[way], BALL, BOX)


def test_opening_starts_as_the_ball_and_ends_as_a_normal_window() -> None:
    first, last = ends("open")
    assert (first.x, first.y) == (BALL.x, BALL.y)
    assert first.half_width == first.half_height == first.corner == BALL.radius
    assert (first.box, first.hole, first.fade) == (0, 0, 0)
    assert last.fade == pytest.approx(1)  # nothing stays on the border


def test_closing_starts_unseen_and_ends_as_the_ball() -> None:
    first, last = ends("close")
    assert first.fade == 1 and first.hole == 1
    assert (last.x, last.y, last.half_width, last.half_height, last.corner) == pytest.approx(
        (BALL.x, BALL.y, *[BALL.radius] * 3)
    )
    assert last.box == 0


@pytest.mark.parametrize("way", ["open", "close"])
def test_the_window_appears_and_goes_behind_full_water(way: Way) -> None:
    s = shape(way, SWAP[way], BALL, BOX)
    assert (s.x, s.y) == pytest.approx(MIDDLE)
    assert (s.half_width * 2, s.half_height * 2) == pytest.approx((BOX.width, BOX.height))
    assert (s.corner, s.box, s.loose, s.hole, s.fade) == pytest.approx((10, 1, 0, 0, 0))


def test_closing_gathers_in_the_middle_before_it_rises() -> None:
    s = shape("close", door.FILL + door.SHRINK, BALL, BOX)
    assert (s.x, s.y) == pytest.approx(MIDDLE)
    assert s.half_width == pytest.approx(LARGE / 2) and s.corner == pytest.approx(LARGE / 2)


@pytest.mark.parametrize("way", ["open", "close"])
def test_nothing_jumps_and_nothing_leaves_its_place(way: Way) -> None:
    shapes = [shape(way, t, BALL, BOX) for t in times(way)]
    for a, b in pairwise(shapes):
        assert abs(a.y - b.y) < 30 and abs(a.half_width - b.half_width) < 30
        assert abs(a.hole - b.hole) < 0.12 and abs(a.fade - b.fade) < 0.12
    for s in shapes:
        assert 0 <= s.corner <= min(s.half_width, s.half_height) + 0.001
        _, _, width, height = around(s, 1)
        assert width <= BOX.width + 40 and height <= BOX.height + 40


def paint(s: door.Shape) -> tuple[bytes, int, int]:
    try:
        painter = Painter(door.program())
    except OSError:
        pytest.skip("no OpenGL here")
    memory: list[ctypes.Array[ctypes.c_char]] = []
    row = 1200

    def into(_width: int, height: int) -> tuple[int, int]:
        memory.append(ctypes.create_string_buffer(row * height * 4))
        return ctypes.addressof(memory[0]), row

    place = door.draw(painter, s, LOOKS["idle"], 1.0, 1.0, 1.0, into)
    painter.close()
    assert place is not None
    return memory[0].raw, place[2], place[3]


def alpha(picture: bytes, x: int, y: int) -> int:
    return picture[(y * 1200 + x) * 4 + 3]


def test_the_water_covers_the_window_then_leaves_only_the_border() -> None:
    full, width, height = paint(shape("open", SWAP["open"], BALL, BOX))
    across, down = width // 2, height // 2
    assert all(alpha(full, *at) == 255 for at in ((across, down), (20, 20), (across, height - 8)))
    border, _, _ = paint(door.Shape(960, 540, 540, 356, 0, 1, 0, 1, 0))
    assert alpha(border, across, down) == 0
    assert alpha(border, 4, down) > 200 and alpha(border, across, 4) > 200


def test_the_water_is_as_round_as_the_window() -> None:
    """Else it would stand out behind the round corners of the window on Windows 11."""
    full, width, height = paint(shape("open", SWAP["open"], BALL, BOX))
    left, top = round((width - BOX.width) / 2), round((height - BOX.height) / 2)
    assert alpha(full, left, top) == 0 and alpha(full, left + 5, top + 5) == 255
    square, _, _ = paint(shape("open", SWAP["open"], BALL, replace(BOX, corner=0)))
    assert alpha(square, left + 1, top + 1) > 100  # as Windows 10 draws its windows


def test_without_a_graphics_chip_there_is_no_animation() -> None:
    s = shape("open", 0, BALL, BOX)
    assert door.draw(None, s, LOOKS["idle"], 0, 0, 1, lambda _w, _h: (0, 0)) is None


class _OneColour:
    """A driver that miscalculates and reports no error."""

    plain = False

    def __init__(self, colour: bytes) -> None:
        self.colour = colour

    def paint(self, width: int, height: int, _v: object, _f: int, into: tuple[int, int]) -> None:
        line = b"\0" * 32 + self.colour * (width - 16) + b"\0" * 32
        for y in range(8, height - 8):
            ctypes.memmove(into[0] + 4 * y * into[1], line, len(line))


@pytest.mark.parametrize("colour", [b"\xff\xff\xff\xff", b"\0\0\0\xff"])
def test_a_white_or_black_sheet_is_never_shown(colour: bytes) -> None:
    memory = ctypes.create_string_buffer(1200 * 800 * 4)
    here = (ctypes.addressof(memory), 1200)
    s = shape("open", SWAP["open"], BALL, BOX)
    with pytest.raises(OSError, match="wrong"):
        door.draw(_OneColour(colour), s, LOOKS["idle"], 1, 1, 1, lambda _w, _h: here)  # type: ignore[arg-type]


@pytest.mark.parametrize("way", ["open", "close"])
def test_real_water_is_never_taken_for_a_mistake(way: Way) -> None:
    try:
        painter = Painter(door.program())
    except OSError:
        pytest.skip("no OpenGL here")
    memory = ctypes.create_string_buffer(1300 * 900 * 4)
    here = (ctypes.addressof(memory), 1300)
    try:
        for look in LOOKS.values():
            for t in times(way, 12):
                s = shape(way, t, BALL, BOX)
                assert door.draw(painter, s, look, t, t, 1, lambda _w, _h: here)
    finally:
        painter.close()
