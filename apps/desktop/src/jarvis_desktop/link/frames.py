"""What the PC and the relay say to each other: many phones over one connection.

``kind (1 byte) | phone number (4 bytes) | data``. The relay gives every phone that
enters the room a number. Also in relay/src/index.ts.
"""

from __future__ import annotations

OPEN, DATA, CLOSE = 1, 2, 3
HEAD = 5


def frame(kind: int, phone: int, data: bytes = b"") -> bytes:
    return bytes((kind,)) + phone.to_bytes(4, "big") + data


def parse(message: bytes) -> tuple[int, int, bytes] | None:
    if len(message) < HEAD or message[0] not in (OPEN, DATA, CLOSE):
        return None
    return message[0], int.from_bytes(message[1:HEAD], "big"), message[HEAD:]
