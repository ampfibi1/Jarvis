"""Request freshness and replay protection."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from datetime import datetime, timedelta

MAX_TTL = timedelta(seconds=60)
CLOCK_SKEW = timedelta(seconds=30)


@dataclass(frozen=True)
class FreshnessError(Exception):
    code: str  # EXPIRED | CLOCK_SKEW | DUPLICATE_REQUEST
    message: str


class ReplayGuard:
    """Rejects stale, future-dated, overlong-TTL and duplicate requests.

    request_ids are remembered until ``expires_at + CLOCK_SKEW``; after that a
    replay would fail the expiry check anyway. Requests issued before the agent
    booted are refused, so the cache does not need to survive restarts.
    """

    def __init__(self, boot_time: datetime) -> None:
        self._boot = boot_time
        self._seen: dict[str, datetime] = {}
        self._lock = threading.Lock()

    def check(
        self, request_id: str, issued_at: datetime, expires_at: datetime, now: datetime
    ) -> None:
        if expires_at <= issued_at or expires_at - issued_at > MAX_TTL:
            raise FreshnessError("EXPIRED", "expires_at must be within 60s after issued_at")
        if issued_at > now + CLOCK_SKEW:
            raise FreshnessError("CLOCK_SKEW", "issued_at is in the future")
        if issued_at < self._boot - CLOCK_SKEW:
            raise FreshnessError("EXPIRED", "request predates agent start")
        if now > expires_at:
            raise FreshnessError("EXPIRED", "request has expired")
        with self._lock:
            self._purge(now)
            if request_id in self._seen:
                raise FreshnessError("DUPLICATE_REQUEST", "request_id already used")
            self._seen[request_id] = expires_at + CLOCK_SKEW

    def _purge(self, now: datetime) -> None:
        stale = [rid for rid, until in self._seen.items() if until < now]
        for rid in stale:
            del self._seen[rid]

    def __len__(self) -> int:
        return len(self._seen)
