"""When somebody speaks, and when they have finished. Pure, so it is unit tested.

Every microphone is differently loud, and so is every room. So speech is what is clearly
louder than the room, which is learned while listening.
"""

from __future__ import annotations

import array
import collections
import io
import math
import sys
import wave
from collections.abc import Iterable
from typing import Literal

RATE = 16_000
FRAME_MS = 50
BYTES = RATE * FRAME_MS // 1000 * 2  # one frame, 16 bit, one channel

END_SILENCE_MS = 1200
COMMAND_SILENCE_MS = 500  # enough after a short command
NO_SPEECH_MS = 15_000
LONGEST_MS = 30_000
SHORTEST_MS = 250

SILENCE = -100.0
_ROOM = -60.0  # until the room is known
_LOUDEST_ROOM = -30.0
_LEARN_MS = 1000
_WARM_UP_MS = 300  # a microphone comes up from nothing, which is not the room
_ABOVE_ROOM = 12.0
_STILL_ABOVE = 8.0
_QUIETEST_SPEECH = -62.0  # a soft voice, or a microphone that is turned down

State = Literal["waiting", "speaking", "done", "nothing"]


def level(frame: bytes) -> float:
    """How loud it is, in dB below the loudest possible."""
    samples = array.array("h", frame)
    if sys.byteorder == "big":
        samples.byteswap()
    if not samples:
        return SILENCE
    power = math.sqrt(sum(s * s for s in samples) / len(samples)) / 32768
    return max(SILENCE, 20 * math.log10(power)) if power else SILENCE


def wav(frames: Iterable[bytes]) -> bytes:
    data = io.BytesIO()
    with wave.open(data, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(b"".join(frames))
    return data.getvalue()


class Ear:
    """Follows one turn of the user. Feed it the level of each frame."""

    def __init__(self, background: float | None = None) -> None:
        self.background = _ROOM if background is None else background
        self.state: State = "waiting"
        self._recent: collections.deque[float] = collections.deque(maxlen=3000 // FRAME_MS)
        self._heard = 0  # frames in this turn
        self._speech: list[float] = []  # levels since they began
        self._quiet = 0

    @property
    def loudness(self) -> float:
        """0 to 1, for the water."""
        now = self._recent[-1] if self._recent else SILENCE
        return max(0.0, min(1.0, (now - self.background - 5) / 30))

    @property
    def quiet_ms(self) -> int:
        """How long nobody has spoken now; 0 while somebody speaks."""
        return self._quiet * FRAME_MS if self.state != "waiting" else 0

    @property
    def spoke(self) -> bool:
        """So far it was speech, not a door."""
        return self._was_speech()

    def feed(self, db: float) -> State:
        if self.state in ("done", "nothing"):
            return self.state
        self._heard += 1
        if self._heard * FRAME_MS <= _WARM_UP_MS:
            return self.state
        self._recent.append(db)
        # Between words the room can be heard, so the quietest moment is the room.
        quietest = max(-80.0, min(self._recent))
        if len(self._recent) * FRAME_MS >= _LEARN_MS:
            self.background = min(_LOUDEST_ROOM, quietest)
        else:
            self.background = min(self.background, quietest)

        if self.state == "waiting":
            loud = [x >= self._starts_at for x in list(self._recent)[-6:]]
            if sum(loud) * FRAME_MS >= 200:
                self.state, self._speech, self._quiet = "speaking", list(self._recent)[-6:], 0
        else:
            self._speech.append(db)
            still = max(self.background + _STILL_ABOVE, _QUIETEST_SPEECH - 4)
            self._quiet = 0 if db >= still else self._quiet + 1
            pause = self._quiet * FRAME_MS >= END_SILENCE_MS
            if pause or len(self._speech) * FRAME_MS >= LONGEST_MS:
                self.state = "done" if self._was_speech() else "waiting"
        if self.state == "waiting" and self._heard * FRAME_MS >= NO_SPEECH_MS:
            self.state = "nothing"
        return self.state

    @property
    def _starts_at(self) -> float:
        return max(self.background + _ABOVE_ROOM, _QUIETEST_SPEECH)

    def _was_speech(self) -> bool:
        """Now that the room is known: was it more than the fan, or a door?"""
        loud = sum(x >= self._starts_at for x in self._speech)
        return loud * FRAME_MS >= SHORTEST_MS
