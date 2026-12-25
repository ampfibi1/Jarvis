"""The water bar: a small stream of water at the top of the PC's screen.

Once JARVIS is set up this is all that stays visible. It rests as a thin bar and
grows only when there is something to say: a step being done, a question, an
approval waiting on the phone, the result. This file decides what it shows and
how it moves; water.py draws it and island_window.py puts it on the screen.

It has no fixed shape: it flows, sloshes when it is touched, splashes and drips, and the
desktop shows through it.

The springs and "small until needed" follow Atoll (dynamic-island-windows, MIT licensed);
see THIRD_PARTY_NOTICES.md.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Literal

from jarvis_desktop.orchestration.instant import done_word

Mode = Literal[
    "idle", "listening", "thinking", "working", "waiting", "control", "done", "failed", "stopped"
]
RGB = tuple[int, int, int]

# Sizes in 96-dpi pixels.
REST = (164, 22)
OPEN_HEIGHT = 44
MIN_OPEN, MAX_OPEN = 230, 470
LEFT, RIGHT = 27, 27  # from the round ends to the words
STOP_SIZE = 25
TOP = 15  # room for splashes above the water
MAX_SIZE = (MAX_OPEN + 40, 124)  # and below it, for falling drops

RESULT_SECONDS = 5.0
HELLO_SECONDS = 6.0
FINISHED = ("completed", "failed", "cancelled")


@dataclass(frozen=True)
class Look:
    lit: RGB  # thin water
    deep: RGB  # thick water
    pace: float  # how fast it flows
    wild: float  # 0 still .. 1 splashing


_BLUE, _AMBER = ((143, 208, 238), (11, 63, 115)), ((255, 213, 138), (122, 67, 0))
_GREEN, _RED = ((143, 240, 192), (10, 90, 60)), ((255, 138, 146), (176, 12, 34))

LOOKS: dict[Mode, Look] = {
    "idle": Look(*_BLUE, 0.7, 0.1),
    "listening": Look(*_BLUE, 0.7, 0.15),
    "thinking": Look(*_BLUE, 1.3, 0.35),
    "working": Look(*_BLUE, 1.9, 0.5),
    "waiting": Look(*_AMBER, 1.1, 0.25),
    "control": Look(*_GREEN, 1.0, 0.2),
    "done": Look(*_GREEN, 1.4, 0.35),
    "failed": Look((255, 184, 143), (128, 44, 6), 0.5, 0.1),
    "stopped": Look(*_RED, 0.12, 0.0),
}
STOP_LOOK = Look(*_RED, 0.0, 0.0)


@dataclass(frozen=True)
class View:
    mode: Mode
    text: str = ""
    stop: bool = False  # offer the STOP button


class Island:
    """What the bar shows now, from the agent's status."""

    def __init__(self, hello: str = "") -> None:
        self._running: str | None = None
        self._note: View | None = View("done", hello) if hello else None
        self._note_until: float | None = None

    def view(self, status: dict[str, Any] | None, now: float, hover: bool = False) -> View:
        if self._note is not None and self._note_until is None:
            self._note_until = now + HELLO_SECONDS
        view = self._busy(status, now)
        if view is not None:
            return view
        if self._note is not None and self._note_until is not None and now < self._note_until:
            return self._note
        self._note = None
        return View("idle", "JARVIS is ready · click to open" if hover else "")

    def _busy(self, status: dict[str, Any] | None, now: float) -> View | None:
        if status is None:
            return View("stopped", "JARVIS is not running")
        if status.get("state") == "stopped":
            self._running = None
            return View("stopped", "Stopped · click to open")
        task = status.get("active_task") or {}
        state = task.get("state")
        if not state or state in FINISHED:
            if self._running and self._running == task.get("task_id"):
                self._finish(task, now)
            self._running = None
            voice = status.get("voice")
            if voice == "listening":
                return View("listening", "Listening")
            if voice == "thinking":
                return View("thinking", "One moment")
            if status.get("control_owner") == "human":
                return View("control", "Controlled from your phone", stop=True)
            return None
        self._running = task.get("task_id")
        self._note = None
        if status.get("pending_approvals"):
            return View("waiting", "Needs your OK on your phone", stop=True)
        if state == "needs_user_input":
            return View("waiting", str(task.get("question") or "Has a question"), stop=True)
        if status.get("control_owner") == "human":
            return View("control", "Controlled from your phone", stop=True)
        if state in ("paused", "connection_lost"):
            return View("waiting", str(task.get("message") or "Paused"), stop=True)
        step = next(
            (s for s in reversed(task.get("steps") or []) if s.get("state") == "running"), None
        )
        text = (step or {}).get("description") or task.get("instruction") or "Working"
        return View("working", str(text), stop=True)

    def _finish(self, task: dict[str, Any], now: float) -> None:
        if task.get("state") == "cancelled":
            return
        ok = task.get("state") == "completed"
        text = task.get("message") or (done_word(task.get("language") or "en") if ok else "")
        self._note = View("done" if ok else "failed", str(text or "That did not work"))
        self._note_until = now + RESULT_SECONDS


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


def open_width(text_width: float, stop: bool) -> float:
    """Width of the grown stream for a text this wide."""
    wanted = text_width + LEFT + RIGHT + (STOP_SIZE if stop else 0)
    return min(MAX_OPEN, max(MIN_OPEN, wanted))
