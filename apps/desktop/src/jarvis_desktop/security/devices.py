"""Phone pairing and per-device credentials.

Pairing: the PC owner asks the running agent for a one-time code (local token
required). The phone exchanges the code for a device id + 256-bit secret.
Only SHA-256(secret) is stored; credentials can be revoked at any time.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from jarvis_desktop.security.ratelimit import TokenBucket
from jarvis_desktop.storage.database import Database

CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I/L
CODE_LENGTH = 8
CODE_TTL_S = 120
CODE_MAX_ATTEMPTS = 5
DEVICE_NAME_RE = re.compile(r"^[\w .'()-]{1,40}$", re.UNICODE)
_NAME_DROP_RE = re.compile(r"[^\w .'()-]+", re.UNICODE)


def clean_device_name(raw: str) -> str:
    """Make a phone's name safe to store and show (emoji, curly quotes, ... dropped).

    A name the user typed should never make pairing fail.
    """
    name = raw.replace("\u2019", "'").replace("\u2018", "'")
    name = " ".join(_NAME_DROP_RE.sub(" ", name).split())[:40].strip()
    return name or "Phone"


class PairingError(Exception):
    pass


@dataclass(frozen=True)
class Principal:
    kind: str  # "local" | "device"
    device_id: str | None = None
    name: str = "this PC"


LOCAL = Principal("local")


def _hash(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def normalize_code(code: str) -> str:
    return re.sub(r"[\s-]", "", code).upper()


@dataclass
class _PendingCode:
    code: str
    expires: float
    attempts: int = 0


class DeviceRegistry:
    def __init__(self, db: Database, clock: Callable[[], float] = time.monotonic) -> None:
        self._db = db
        self._clock = clock
        self._pending: _PendingCode | None = None
        self._lock = threading.Lock()
        self._limiter = TokenBucket(5 / 60, 5, clock=clock)

    # --- pairing --------------------------------------------------------------
    def start_pairing(self) -> tuple[str, int]:
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
        with self._lock:
            self._pending = _PendingCode(code, self._clock() + CODE_TTL_S)
        return code, CODE_TTL_S

    def pair(self, code: str, device_name: str) -> tuple[str, str, str]:
        """Return (device_id, secret, name). Raises PairingError (generic message)."""
        if not self._limiter.try_take():
            raise PairingError("too many pairing attempts")
        name = clean_device_name(device_name)
        if not DEVICE_NAME_RE.match(name):
            raise PairingError("invalid device name")
        with self._lock:
            pending = self._pending
            if pending is None or self._clock() > pending.expires:
                self._pending = None
                raise PairingError("no active pairing code")
            pending.attempts += 1
            if not hmac.compare_digest(pending.code.encode(), normalize_code(code).encode()):
                if pending.attempts >= CODE_MAX_ATTEMPTS:
                    self._pending = None
                raise PairingError("pairing failed")
            self._pending = None  # single use
        device_id = uuid.uuid4().hex[:16]
        secret = secrets.token_urlsafe(32)
        self._db.execute(
            "INSERT INTO devices(device_id, name, secret_hash, created_at) VALUES (?,?,?,?)",
            (device_id, name, _hash(secret), _now_iso()),
        )
        return device_id, secret, name

    # --- credentials ------------------------------------------------------------
    def authenticate(self, credential: str) -> Principal | None:
        device_id, sep, secret = credential.partition(".")
        if not sep or not re.fullmatch(r"[0-9a-f]{16}", device_id) or not secret:
            return None
        rows = self._db.execute(
            "SELECT name, secret_hash, revoked_at FROM devices WHERE device_id=?", (device_id,)
        )
        # Compare against a dummy hash when unknown to keep timing uniform.
        stored = rows[0]["secret_hash"] if rows else _hash("unknown-device")
        ok = hmac.compare_digest(stored, _hash(secret))
        if not rows or not ok or rows[0]["revoked_at"] is not None:
            return None
        self._db.try_execute(
            "UPDATE devices SET last_seen=? WHERE device_id=?", (_now_iso(), device_id)
        )
        return Principal("device", device_id, rows[0]["name"])

    def list_devices(self) -> list[dict[str, str | None]]:
        rows = self._db.execute(
            "SELECT device_id, name, created_at, last_seen, revoked_at FROM devices "
            "ORDER BY created_at"
        )
        return [dict(r) for r in rows]

    def revoke(self, device_id: str) -> bool:
        rows = self._db.execute(
            "SELECT 1 FROM devices WHERE device_id=? AND revoked_at IS NULL", (device_id,)
        )
        if not rows:
            return False
        self._db.execute(
            "UPDATE devices SET revoked_at=? WHERE device_id=?", (_now_iso(), device_id)
        )
        return True
