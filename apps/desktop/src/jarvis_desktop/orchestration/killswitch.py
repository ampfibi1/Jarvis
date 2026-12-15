"""Latched emergency stop shared by the API, executor and input adapters."""

from __future__ import annotations

import threading
from datetime import UTC, datetime


class KillSwitch:
    def __init__(self) -> None:
        self.event = threading.Event()
        self.reason: str | None = None
        self.since: datetime | None = None
        self._lock = threading.Lock()

    @property
    def tripped(self) -> bool:
        return self.event.is_set()

    def trip(self, reason: str) -> bool:
        """Latch the stop. Returns True if this call changed the state."""
        with self._lock:
            if self.event.is_set():
                return False
            self.reason = reason
            self.since = datetime.now(UTC)
            self.event.set()
            return True

    def reset(self) -> bool:
        with self._lock:
            if not self.event.is_set():
                return False
            self.event.clear()
            self.reason = None
            self.since = None
            return True
