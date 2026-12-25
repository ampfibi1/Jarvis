"""A relay to run yourself: ``jarvis-desktop relay``. Same rules as relay/src/index.ts.

A room belongs to the PC that knows the secret its name was made from. The relay
passes sealed messages between that PC and the phones in its room. It keeps nothing
and cannot read, change or repeat a message without being noticed.

Put it behind a web server that adds HTTPS. JARVIS accepts only https:// relays.
"""

from __future__ import annotations

import asyncio
import contextlib
import hmac
import logging
import re
from dataclasses import dataclass, field

from websockets.asyncio.server import Server, ServerConnection
from websockets.asyncio.server import serve as ws_serve
from websockets.exceptions import ConnectionClosed

from jarvis_desktop.link.frames import CLOSE, DATA, HEAD, OPEN, frame, parse
from jarvis_desktop.link.identity import room_of
from jarvis_desktop.link.noise import MAX_MESSAGE

log = logging.getLogger(__name__)

MAX_PHONES = 16
_PATH = re.compile(r"/v1/(host|phone)/([A-Za-z0-9_-]{22})")


@dataclass
class _Room:
    host: ServerConnection
    phones: dict[int, ServerConnection] = field(default_factory=dict)
    last: int = 0


class Relay:
    def __init__(self) -> None:
        self.rooms: dict[str, _Room] = {}

    async def handle(self, ws: ServerConnection) -> None:
        request = ws.request
        found = _PATH.fullmatch(request.path) if request is not None else None
        if request is None or found is None:
            await ws.close(4404, "no such page")
            return
        with contextlib.suppress(ConnectionClosed):
            if found[1] == "host":
                await self._host(ws, found[2], request.headers.get("Authorization", ""))
            else:
                await self._phone(ws, found[2])

    async def _host(self, ws: ServerConnection, name: str, authorization: str) -> None:
        secret = authorization.removeprefix("Bearer ")
        if not hmac.compare_digest(room_of(secret), name):
            await ws.close(4403, "not your room")
            return
        old = self.rooms.get(name)
        room = self.rooms[name] = _Room(ws)
        if old is not None:  # the PC came back before its old connection was noticed as dead
            await self._empty(old)
            await old.host.close(4409, "connected again")
        try:
            async for message in ws:
                got = parse(message) if isinstance(message, bytes) else None
                phone = room.phones.get(got[1]) if got else None
                if got is None or phone is None:
                    continue
                if got[0] == DATA:
                    with contextlib.suppress(ConnectionClosed):
                        await phone.send(got[2])
                elif got[0] == CLOSE:
                    await phone.close(1000)
        finally:
            if self.rooms.get(name) is room:
                del self.rooms[name]
            await self._empty(room)

    async def _empty(self, room: _Room) -> None:
        phones = list(room.phones.values())
        await asyncio.gather(*(p.close(4503, "the PC left") for p in phones))

    async def _phone(self, ws: ServerConnection, name: str) -> None:
        room = self.rooms.get(name)
        if room is None:
            await ws.close(4503, "the PC is not here")
            return
        if len(room.phones) >= MAX_PHONES:
            await ws.close(4429, "too many connections")
            return
        room.last = number = (room.last + 1) % 2**32
        room.phones[number] = ws
        try:
            await room.host.send(frame(OPEN, number))
            async for message in ws:
                if isinstance(message, bytes):
                    await room.host.send(frame(DATA, number, message))
        finally:
            room.phones.pop(number, None)
            with contextlib.suppress(ConnectionClosed):
                await room.host.send(frame(CLOSE, number))


async def start(host: str, port: int) -> Server:
    return await ws_serve(
        Relay().handle,
        host,
        port,
        max_size=MAX_MESSAGE + HEAD,
        compression=None,
        server_header=None,
    )


async def run(host: str, port: int) -> None:
    server = await start(host, port)
    log.info("relay listening", extra={"fields": {"host": host, "port": port}})
    await server.serve_forever()
