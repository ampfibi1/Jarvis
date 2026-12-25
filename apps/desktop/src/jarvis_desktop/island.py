"""The island: a ball of water at the top of the PC's screen.

Once JARVIS is set up this is all that stays visible, and it has no words: they are on the
phone. It vibrates while JARVIS listens, the water in it runs while JARVIS works, and its
colour says the rest. This file decides what it shows and how it moves; island_art.py draws
it and island_window.py puts it on the screen.

The springs follow Atoll (dynamic-island-windows, MIT licensed); see THIRD_PARTY_NOTICES.md.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Literal

Mode = Literal[
    "idle", "listening", "thinking", "working", "waiting", "control", "done", "failed", "stopped"
]
RGB = tuple[int, int, int]

# Across the ball, in 96-dpi pixels.
SMALL, LARGE = 76.0, 120.0
TOP = 10  # from the edge of the screen
SIDE = 172  # of the window: the ball grows a little too far, and the mouse pulls water out

RESULT_SECONDS = 5.0
FINISHED = ("completed", "failed", "cancelled")


@dataclass(frozen=True)
class Look:
    lit: RGB  # thin water
    deep: RGB  # thick water
    pace: float  # how fast it flows
    asks: float = 0.0  # amber light from the edge


_BLUE = ((143, 208, 238), (11, 63, 115))
_GREEN, _RED = ((143, 240, 192), (10, 90, 60)), ((255, 138, 146), (150, 10, 30))

LOOKS: dict[Mode, Look] = {
    "idle": Look(*_BLUE, 0.7),
    "listening": Look(*_BLUE, 0.9),
    "thinking": Look(*_BLUE, 2.6),
    "working": Look(*_BLUE, 3.2),
    "waiting": Look(*_BLUE, 1.0, asks=1.0),
    "control": Look(*_GREEN, 1.6),
    "done": Look(*_GREEN, 1.2),
    "failed": Look((255, 184, 143), (128, 44, 6), 0.5),
    "stopped": Look(*_RED, 0.12),
}


class Island:
    """What the ball shows now, from the agent's status."""

    def __init__(self) -> None:
        self._running: str | None = None
        self._result: Mode | None = None
        self._result_until = 0.0

    def mode(self, status: dict[str, Any] | None, now: float) -> Mode:
        busy = self._busy(status, now)
        if busy is not None:
            return busy
        if self._result is not None and now < self._result_until:
            return self._result
        self._result = None
        return "idle"

    def _busy(self, status: dict[str, Any] | None, now: float) -> Mode | None:
        if status is None:
            return "stopped"
        if status.get("state") == "stopped":
            self._running = None
            return "stopped"
        task = status.get("active_task") or {}
        state = task.get("state")
        human = status.get("control_owner") == "human"
        if not state or state in FINISHED:
            if self._running and self._running == task.get("task_id") and state != "cancelled":
                self._result = "done" if state == "completed" else "failed"
                self._result_until = now + RESULT_SECONDS
            self._running = None
            voice = status.get("voice")
            if voice == "listening":
                return "listening"
            if voice == "thinking":
                return "thinking"
            return "control" if human else None
        self._running = task.get("task_id")
        self._result = None
        if status.get("pending_approvals") or state == "needs_user_input":
            return "waiting"
        if human:
            return "control"
        return "waiting" if state in ("paused", "connection_lost") else "working"


class Spring:
    """Moves to its target and settles after one small overshoot, like a drop."""

    def __init__(self, value: float, stiffness: float = 300, damping: float = 27) -> None:
        self.value = self.target = value
        self.speed = 0.0
        self._k, self._c = stiffness, damping

    def step(self, dt: float) -> float:
        # Small steps: a late frame must not make it swing out.
        for _ in range(max(1, math.ceil(dt / 0.008))):
            h = min(dt, 0.1) / max(1, math.ceil(dt / 0.008))
            self.speed += (self._k * (self.target - self.value) - self._c * self.speed) * h
            self.value += self.speed * h
        if abs(self.target - self.value) < 0.05 and abs(self.speed) < 0.5:
            self.value, self.speed = self.target, 0.0
        return self.value

    def jump(self) -> None:
        self.value, self.speed = self.target, 0.0

    @property
    def settled(self) -> bool:
        return self.value == self.target


def murmur(clock: float) -> float:
    """How strongly the ball vibrates while a phone listens. Made up: the PC does not hear
    how loud the voice is there."""
    wave = 0.45 + 0.35 * math.sin(clock * 2.3) * math.sin(clock * 0.9)
    return wave + 0.25 * abs(math.sin(clock * 5.1))


class Stir:
    """The mouse in the water: rings run from where it is, and water follows it and swings back.

    Places are in radii of the ball, from its middle.
    """

    def __init__(self) -> None:
        self._x = self._y = 0.0
        self._force = 0.0
        self._out = [0.0, 0.0]  # how far the water is pulled out, and how fast it moves
        self._speed = [0.0, 0.0]

    def move(self, x: float, y: float) -> None:
        if self._force > 0.1:  # else: the mouse has only just come
            for i, by in enumerate((x - self._x, y - self._y)):
                self._speed[i] = max(-4.0, min(4.0, self._speed[i] + 5.0 * by))
        self._x, self._y = x, y
        self._force = min(1.0, self._force + 0.2)

    def step(self, dt: float) -> None:
        self._force *= math.exp(-1.8 * dt)
        while dt > 0:  # small steps stay calm after a late picture
            by = min(dt, 0.01)
            for i in (0, 1):
                self._speed[i] -= (130.0 * self._out[i] + 7.0 * self._speed[i]) * by
                self._out[i] += self._speed[i] * by
            dt -= by

    @property
    def calm(self) -> bool:
        return self._force < 0.04

    @property
    def touch(self) -> tuple[float, float, float]:
        return self._x, self._y, self._force

    @property
    def pull(self) -> tuple[float, float]:
        """For the drawing, where the water sticks out on the other side of this."""
        far = max(1.0, math.hypot(*self._out) / 0.35)
        return -self._out[0] / far, -self._out[1] / far
