"""The water bar: a small pill of flowing water at the top of the PC's screen.

Once JARVIS is set up this is all that stays visible. It rests as a thin bar and
grows only when there is something to say: a step being done, a question, an
approval waiting on the phone, the result. This file decides what it shows and
how it moves; water.py draws it and island_window.py puts it on the screen.

It is drawn as clear glass: the desktop shows behind it, and the water has depth.

The flowing layers follow Opensky's voice wave, the springs and the "small until
needed" pill follow Atoll (dynamic-island-windows). Both are MIT licensed; see
THIRD_PARTY_NOTICES.md.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Literal

from jarvis_desktop.orchestration.instant import done_word

Mode = Literal["idle", "working", "waiting", "control", "done", "failed", "stopped"]
RGB = tuple[int, int, int]

# Sizes in 96-dpi pixels.
REST = (150, 26)
OPEN_HEIGHT = 40
MIN_OPEN, MAX_OPEN = 190, 420
PADDING = 18
STOP_SIZE = 26
SHADOW = 9  # room for the shadow around the pill
MAX_SIZE = (MAX_OPEN + 12 + 2 * SHADOW, OPEN_HEIGHT + 4 + 2 * SHADOW)

RESULT_SECONDS = 5.0
HELLO_SECONDS = 6.0
FINISHED = ("completed", "failed", "cancelled")


@dataclass(frozen=True)
class Look:
    water: RGB
    fill: float  # how much of the pill is water
    pace: float  # swells per second
    swell: float  # height of the waves, as a part of the pill


LOOKS: dict[Mode, Look] = {
    "idle": Look((98, 210, 232), 0.5, 0.16, 0.2),
    "working": Look((98, 210, 232), 0.5, 0.45, 0.28),
    "waiting": Look((246, 189, 85), 0.48, 0.3, 0.2),
    "control": Look((82, 223, 160), 0.48, 0.3, 0.2),
    "done": Look((82, 223, 160), 0.56, 0.4, 0.2),
    "failed": Look((246, 140, 85), 0.42, 0.14, 0.12),
    "stopped": Look((217, 54, 62), 0.36, 0.05, 0.03),
}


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
    """Width of the grown pill for a text this wide."""
    wanted = text_width + 2 * PADDING + (STOP_SIZE if stop else 0)
    return min(MAX_OPEN, max(MIN_OPEN, wanted))
