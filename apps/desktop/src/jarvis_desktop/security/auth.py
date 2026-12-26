"""Phase 1 local authentication: a per-start random bearer token.

The token is regenerated on every start, written to a file only the current
user can read, compared in constant time and never logged. Phase 3 replaces
this with paired, revocable per-device credentials.
"""

from __future__ import annotations

import contextlib
import hmac
import os
import secrets
from pathlib import Path

TOKEN_FILENAME = "session.token"  # noqa: S105 - a file name, not a secret


def generate_token() -> str:
    return secrets.token_urlsafe(32)


def write_token_file(data_dir: Path, token: str) -> Path:
    data_dir.mkdir(parents=True, exist_ok=True)
    path = data_dir / TOKEN_FILENAME
    # Written beside it and then moved: a program that reads it right now never gets half a token.
    new = data_dir / f"{TOKEN_FILENAME}.new"
    with contextlib.suppress(FileNotFoundError):
        new.unlink()
    # O_EXCL: never write through a pre-planted file or symlink.
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    fd = os.open(new, flags, 0o600)
    with os.fdopen(fd, "w", encoding="ascii") as f:
        f.write(token)
    new.replace(path)
    # On Windows, mode bits are mostly ignored; %LOCALAPPDATA% is per-user by
    # default (see docs/SECURITY.md - to be verified on the target PC).
    return path


def read_token_file(data_dir: Path) -> str:
    return (data_dir / TOKEN_FILENAME).read_text(encoding="ascii").strip()


def remove_token_file(data_dir: Path) -> None:
    with contextlib.suppress(FileNotFoundError):
        (data_dir / TOKEN_FILENAME).unlink()


def token_matches(expected: str, authorization_header: str | None) -> bool:
    if not authorization_header:
        return False
    scheme, _, presented = authorization_header.partition(" ")
    if scheme.lower() != "bearer" or not presented:
        return False
    return hmac.compare_digest(expected.encode(), presented.strip().encode())
