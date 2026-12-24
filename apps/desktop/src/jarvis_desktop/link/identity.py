"""This PC's keys for the connection: made once, kept in the data folder.

``key`` is what phones recognise the PC by. ``relay_secret`` only proves to the relay
that a room is ours: the room's name is its hash, so it can be told to anybody.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path

from jarvis_desktop.link.noise import KEY_LEN, public_key

FILE_NAME = "link.json"


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def room_of(relay_secret: str) -> str:
    """22 characters: the first half of the SHA-256 of the secret."""
    return b64(hashlib.sha256(relay_secret.encode()).digest()[:16])


@dataclass(frozen=True)
class Identity:
    private: bytes = field(repr=False)
    relay_secret: str = field(repr=False)

    @property
    def public(self) -> bytes:
        return public_key(self.private)

    @property
    def room(self) -> str:
        return room_of(self.relay_secret)


def load_identity(data_dir: Path) -> Identity:
    """The saved keys, or new ones. New keys mean that every phone has to pair again."""
    path = data_dir / FILE_NAME
    try:
        saved = json.loads(path.read_text(encoding="ascii"))
        private, relay_secret = unb64(saved["key"]), saved["relay_secret"]
        if len(private) == KEY_LEN and isinstance(relay_secret, str) and len(relay_secret) >= 43:
            return Identity(private, relay_secret)
    except (FileNotFoundError, ValueError, KeyError, TypeError):
        pass
    new = Identity(secrets.token_bytes(KEY_LEN), secrets.token_urlsafe(32))
    data_dir.mkdir(parents=True, exist_ok=True)
    with contextlib.suppress(FileNotFoundError):
        path.unlink()
    # O_EXCL: never write through a file or symlink somebody put there.
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="ascii") as f:
        json.dump({"key": b64(new.private), "relay_secret": new.relay_secret}, f)
    return new
