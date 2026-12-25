"""Unit: auth token handling, replay guard, rate limiter, kill switch, log redaction."""

from __future__ import annotations

import logging
import os
import stat
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from jarvis_desktop.logging_setup import RedactingFilter
from jarvis_desktop.orchestration.killswitch import KillSwitch
from jarvis_desktop.security.auth import (
    generate_token,
    read_token_file,
    remove_token_file,
    token_matches,
    write_token_file,
)
from jarvis_desktop.security.ratelimit import TokenBucket
from jarvis_desktop.security.replay import FreshnessError, ReplayGuard
from jarvis_desktop.storage.audit import redact_args, truncate_title


def test_token_is_random_and_long() -> None:
    a, b = generate_token(), generate_token()
    assert a != b and len(a) >= 43


def test_token_file_roundtrip_and_permissions(tmp_path: Path) -> None:
    path = write_token_file(tmp_path, "abc")
    assert read_token_file(tmp_path) == "abc"
    if sys.platform != "win32":
        assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    # Rotates: a second write replaces the file.
    write_token_file(tmp_path, "def")
    assert read_token_file(tmp_path) == "def"
    remove_token_file(tmp_path)
    assert not path.exists()


@pytest.mark.parametrize(
    ("header", "ok"),
    [
        ("Bearer secret", True),
        ("bearer secret", True),
        ("Bearer wrong", False),
        ("Basic secret", False),
        ("secret", False),
        ("Bearer ", False),
        ("", False),
        (None, False),
    ],
)
def test_token_matches(header: str | None, ok: bool) -> None:
    assert token_matches("secret", header) is ok


T0 = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)


def _check(g: ReplayGuard, rid: str, issued: datetime, ttl: float, now: datetime) -> None:
    g.check(rid, issued, issued + timedelta(seconds=ttl), now)


def test_replay_guard_accepts_fresh_and_rejects_duplicate() -> None:
    g = ReplayGuard(T0)
    _check(g, "r1", T0 + timedelta(seconds=5), 30, T0 + timedelta(seconds=6))
    with pytest.raises(FreshnessError) as e:
        _check(g, "r1", T0 + timedelta(seconds=5), 30, T0 + timedelta(seconds=7))
    assert e.value.code == "DUPLICATE_REQUEST"


@pytest.mark.parametrize(
    ("issued_offset", "ttl", "now_offset", "code"),
    [
        (5, 30, 40, "EXPIRED"),  # past expiry
        (5, 61, 6, "EXPIRED"),  # ttl too long
        (5, 0, 6, "EXPIRED"),  # zero ttl
        (100, 30, 5, "CLOCK_SKEW"),  # issued in the future
        (-3600, 30, 5, "EXPIRED"),  # before boot
    ],
)
def test_replay_guard_freshness(issued_offset: int, ttl: int, now_offset: int, code: str) -> None:
    g = ReplayGuard(T0)
    with pytest.raises(FreshnessError) as e:
        _check(
            g, "r", T0 + timedelta(seconds=issued_offset), ttl, T0 + timedelta(seconds=now_offset)
        )
    assert e.value.code == code


def test_replay_cache_is_purged() -> None:
    g = ReplayGuard(T0)
    _check(g, "r1", T0, 10, T0 + timedelta(seconds=1))
    _check(g, "r2", T0 + timedelta(seconds=100), 10, T0 + timedelta(seconds=101))
    assert len(g) == 1


def test_token_bucket() -> None:
    t = [0.0]
    b = TokenBucket(rate_per_s=1, burst=2, clock=lambda: t[0])
    assert b.try_take() and b.try_take() and not b.try_take()
    t[0] = 1.0
    assert b.try_take() and not b.try_take()


def test_kill_switch_latches() -> None:
    k = KillSwitch()
    assert k.trip("a") and not k.trip("b")
    assert k.tripped and k.reason == "a"
    assert k.reset() and not k.tripped and not k.reset()


def test_log_redaction() -> None:
    f = RedactingFilter()
    f.add_secret("s3cr3t-token")
    rec = logging.LogRecord(
        "x", logging.INFO, "f", 1, "auth %s and Bearer abc.def", ("s3cr3t-token",), None
    )
    f.filter(rec)
    assert "s3cr3t-token" not in rec.msg and "abc.def" not in rec.msg


def test_audit_redaction() -> None:
    assert redact_args("keyboard_type", {"text": "password123"}) == {
        "text": {"redacted": True, "len": 11}
    }
    assert redact_args("x", {"x": 1, "secret": "abc", "obj": [1]}) == {
        "x": 1,
        "secret": {"redacted": True, "len": 3},
        "obj": {"redacted": True},
    }
    assert redact_args("keyboard_type", {"text": "x"}, verbose=True) == {"text": "x"}
    assert truncate_title("a" * 100) is not None and len(truncate_title("a" * 100) or "") == 40


def test_json_formatter_scrubs_extra_fields() -> None:
    from jarvis_desktop.logging_setup import REDACTOR, JsonFormatter

    REDACTOR.add_secret("tok-zzz-123")
    rec = logging.LogRecord("x", logging.INFO, "f", 1, "hello", None, None)
    rec.fields = {"leak": "tok-zzz-123"}
    assert "tok-zzz-123" not in JsonFormatter().format(rec)


def test_a_clock_that_is_set_back_does_not_lock_everybody_out() -> None:
    """The PC started with a wrong time, as after Linux on the same PC, and Windows
    corrected it a minute later."""
    seconds = [100.0]
    g = ReplayGuard(T0, monotonic=lambda: seconds[0])
    seconds[0] += 10
    now = T0 - timedelta(hours=6)
    _check(g, "r1", now, 30, now)
    with pytest.raises(FreshnessError):  # still nothing from before the start
        _check(g, "r2", now - timedelta(seconds=50), 60, now)
