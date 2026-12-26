"""How the water ball becomes the JARVIS window, and the window the ball again.

Opening: the ball falls to the middle of the window's place and spreads to its shape. Then
the water opens from the middle, only the border stays, and that fades: a normal window.
Closing is the way back. This file decides the shape at every moment and draws it;
water_door.py puts it on the screen. Everything is in pixels of the screen.
"""

from __future__ import annotations

import ctypes
import math
from collections.abc import Callable
from dataclasses import dataclass, replace
from functools import cache
from typing import Literal

from jarvis_desktop.island import LARGE, Look
from jarvis_desktop.water_gl import ASSETS, SHADER, Painter

Way = Literal["open", "close"]

# Seconds. Opening: spread, clear, fade. Closing: fill, shrink, rise.
SPREAD, CLEAR, FADE = 0.62, 0.34, 0.22
FILL, SHRINK, RISE = 0.28, 0.48, 0.46
LENGTH: dict[Way, float] = {"open": SPREAD + CLEAR + FADE, "close": FILL + SHRINK + RISE}
# From here on (open) or up to here (close) the window is under the water.
STREAM = 1.5  # waves a second that pass on the way to the sides
SWAP: dict[Way, float] = {"open": SPREAD, "close": FILL}


@dataclass(frozen=True)
class Ball:
    x: float  # its middle
    y: float
    radius: float


@dataclass(frozen=True)
class Box:
    left: float
    top: float
    width: float
    height: float
    corner: float = 0.0  # how round Windows draws it


@dataclass(frozen=True)
class Shape:
    x: float  # its middle
    y: float
    half_width: float
    half_height: float
    corner: float
    box: float = 0.0  # 0: a ball, 1: the window
    loose: float = 1.0  # how much the edge moves
    hole: float = 0.0  # 0: full of water, 1: only the border
    fade: float = 0.0  # 1: nothing left
    push: float = 0.0  # how far the water has streamed to the sides
    pull: float = 0.0  # the ball moves down (or up, below 0) and leaves a tail


def _ease(a: float, b: float, t: float) -> float:
    """From 0 at ``a`` to 1 at ``b``, slow at both ends."""
    x = min(1.0, max(0.0, (t - a) / (b - a)))
    return x * x * x * (x * (x * 6 - 15) + 10)


def _mix(a: float, b: float, by: float) -> float:
    return a + (b - a) * by


def _between(ball: Ball, box: Box, k: float) -> Shape:
    """The ball at 0, the window at 1. It falls first and spreads on the way, wider first."""
    fall, across, down = _ease(0, 0.72, k), _ease(0.2, 0.9, k), _ease(0.3, 1, k)
    long = 0.14 * math.sin(math.pi * min(1.0, k / 0.45))  # a falling drop is longer
    half_width = _mix(ball.radius * (1 - 0.6 * long), box.width / 2, across)
    half_height = _mix(ball.radius * (1 + long), box.height / 2, down)
    square = _ease(0.35, 1, k)
    return Shape(
        _mix(ball.x, box.left + box.width / 2, fall),
        _mix(ball.y, box.top + box.height / 2, fall),
        half_width,
        half_height,
        _mix(min(half_width, half_height), box.corner, square),
        square,
        (1 + 1.6 * math.sin(math.pi * k)) * (1 - _ease(0.7, 1, k)),
        pull=0.9 * math.sin(math.pi * min(1.0, k / 0.45)) * (box.top + box.height / 2 > ball.y),
    )


def shape(way: Way, t: float, ball: Ball, box: Box, scale: float = 1.0) -> Shape:
    """The water ``t`` seconds after the start."""
    now = _shape(way, t, ball, box, scale)
    # It streams to all sides when it opens and gathers again when it closes.
    return replace(now, push=STREAM * (t if way == "open" else -t))


def _shape(way: Way, t: float, ball: Ball, box: Box, scale: float) -> Shape:
    whole = _between(ball, box, 1)
    if way == "open":
        if t < SPREAD:
            return _between(ball, box, t / SPREAD)
        t -= SPREAD
        hole, fade = _ease(0, CLEAR, t), _ease(CLEAR * 0.85, CLEAR + FADE, t)
        return _with(whole, hole, fade)
    if t < FILL:
        return _with(whole, 1 - _ease(FILL * 0.25, FILL, t), 1 - _ease(0, FILL * 0.35, t))
    t -= FILL
    middle = Ball(box.left + box.width / 2, box.top + box.height / 2, LARGE / 2 * scale)
    if t < SHRINK:
        return _between(middle, box, 1 - t / SHRINK)
    up = _ease(0, RISE, t - SHRINK)
    radius = _mix(middle.radius, ball.radius, up)
    x, y = _mix(middle.x, ball.x, up), _mix(middle.y, ball.y, up)
    pull = -0.8 * math.sin(math.pi * up)
    return Shape(x, y, radius, radius, radius, 0, 1 + 0.8 * math.sin(math.pi * up), pull=pull)


def _with(whole: Shape, hole: float, fade: float) -> Shape:
    s = whole
    return Shape(s.x, s.y, s.half_width, s.half_height, s.corner, 1, 0, hole, fade)


def around(s: Shape, scale: float) -> tuple[int, int, int, int]:
    """Left, top, width and height of the picture that holds the water and its waves."""
    room = 14 * scale * min(1.0, s.loose) + 2 + 0.45 * abs(s.pull) * s.corner
    left, top = math.floor(s.x - s.half_width - room), math.floor(s.y - s.half_height - room)
    right, bottom = math.ceil(s.x + s.half_width + room), math.ceil(s.y + s.half_height + room)
    return left, top, right - left, bottom - top


@cache
def program() -> str:
    """The ball's own noise and waves, with a drawing that knows other shapes too."""
    ball = SHADER.read_text(encoding="utf-8")
    return ball[: ball.index("void main()")] + (ASSETS / "door.glsl").read_text(encoding="utf-8")


def draw(
    painter: Painter | None,
    s: Shape,
    look: Look,
    flow: float,
    clock: float,
    scale: float,
    into: Callable[[int, int], tuple[int, int]],
) -> tuple[int, int, int, int] | None:
    """Paints into the memory that ``into(width, height)`` names (address, pixels per row).

    Returns where the picture belongs on the screen; None without a graphics chip.
    """
    if painter is None:
        return None
    left, top, width, height = around(s, scale)
    fine = 2 if max(width, height) < 400 and not painter.plain else 1
    address, row = into(width, height)
    lit, deep = (tuple(c / 255 for c in colour) for colour in (look.lit, look.deep))
    painter.paint(
        width,
        height,
        {
            "u_size": (width, height),
            "u_unit": fine,
            "u_middle": (s.x - left, s.y - top),
            "u_half": (s.half_width, s.half_height),
            "u_corner": s.corner,
            "u_scale": scale,
            "u_box": s.box,
            "u_loose": s.loose,
            "u_push": s.push,
            "u_touch": (0.0, 0.0, 0.0),
            "u_pull": (0.0, s.pull),
            "u_dense": 0.0,
            "u_hole": s.hole,
            "u_fade": s.fade,
            "u_clock": clock,
            "u_time": flow,
            "u_voice": 0.0,
            "u_busy": 0.0,
            "u_asks": look.asks,
            "u_lit": lit,
            "u_deep": deep,
        },
        fine,
        (address, row),
    )
    ends = b"".join(
        ctypes.string_at(address + 4 * (y * row + x), 4)
        for y in (0, height - 1)
        for x in (0, width - 1)
    )
    if any(ends) or _one_colour(address, row, width, height):  # as in island_art.draw
        raise OSError("the graphics driver draws the water wrong")
    return left, top, width, height


def _one_colour(address: int, row: int, width: int, height: int) -> bool:
    """Like island_art.one_colour, from a few hundred dots: this picture may fill the screen
    and has to be ready in a few milliseconds."""
    white = black = solid = 0
    for i in range(16):
        line = ctypes.string_at(address + 4 * row * (height * (2 * i + 1) // 32), 4 * width)
        for j in range(24):
            at = 4 * (width * (2 * j + 1) // 48)
            *colour, alpha = line[at : at + 4]
            if alpha >= 128:
                solid += 1
                white += min(colour) >= 245
                black += max(colour) <= 2
    return max(white, black) > max(8, solid / 2)
