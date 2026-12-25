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
# Messages that wait for one phone: 8 MB, more than the largest picture.
MAX_WAITING = 128
SEND_S = 60.0  # for one message, at most 64 KB
_PATH = re.compile(r"/v1/(host|phone)/([A-Za-z0-9_-]{22})")


class _Phone:
    """A phone, and what waits for it: one that stopped reading must not hold up the
    PC, and with it all other phones."""

    def __init__(self, ws: ServerConnection) -> None:
        self.ws = ws
        self.waiting: asyncio.Queue[bytes | None] = asyncio.Queue(MAX_WAITING)

    async def deliver(self) -> None:
        with contextlib.suppress(ConnectionClosed):
            try:
                while (message := await self.waiting.get()) is not None:
                    async with asyncio.timeout(SEND_S):
                        await self.ws.send(message)
            except TimeoutError:
                self.cut()
            await self.ws.close(1000)

    def cut(self) -> None:
        """Without a goodbye, which would wait behind all that it does not take."""
        self.ws.transport.abort()


@dataclass
class _Room:
    host: ServerConnection
    phones: dict[int, _Phone] = field(default_factory=dict)
    last: int = 0


class Relay:
    def __init__(self) -> None:
        self.rooms: dict[str, _Room] = {}
        self._closing: set[asyncio.Task[None]] = set()

    def _close(self, ws: ServerConnection, code: int, reason: str = "") -> None:
        """Not waited for: somebody who vanished takes ten seconds to say goodbye."""
        task = asyncio.create_task(ws.close(code, reason))
        self._closing.add(task)
        task.add_done_callback(self._closing.discard)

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
            self._empty(old)
            self._close(old.host, 4409, "connected again")
        try:
            async for message in ws:
                got = parse(message) if isinstance(message, bytes) else None
                phone = room.phones.get(got[1]) if got else None
                if got is None or phone is None:
                    continue
                if got[0] not in (DATA, CLOSE):
                    continue
                try:  # the goodbye comes after everything that was said before it
                    phone.waiting.put_nowait(got[2] if got[0] == DATA else None)
                except asyncio.QueueFull:
                    del room.phones[got[1]]
                    phone.cut()
        finally:
            if self.rooms.get(name) is room:
                del self.rooms[name]
            self._empty(room)

    def _empty(self, room: _Room) -> None:
        for phone in room.phones.values():
            self._close(phone.ws, 4503, "the PC left")

    async def _phone(self, ws: ServerConnection, name: str) -> None:
        room = self.rooms.get(name)
        if room is None:
            await ws.close(4503, "the PC is not here")
            return
        if len(room.phones) >= MAX_PHONES:
            await ws.close(4429, "too many connections")
            return
        room.last = number = (room.last + 1) % 2**32
        phone = room.phones[number] = _Phone(ws)
        delivering = asyncio.create_task(phone.deliver())
        try:
            await room.host.send(frame(OPEN, number))
            async for message in ws:
                if not isinstance(message, bytes):
                    continue
                if len(message) > MAX_MESSAGE:  # with its head it would be too long for the PC
                    await ws.close(1009, "message too long")
                    return
                await room.host.send(frame(DATA, number, message))
        finally:
            delivering.cancel()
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
