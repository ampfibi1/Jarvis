"""Whole messages over a sealed connection, and what a phone may ask for with them.

One connection carries one request, like HTTP, or stays open as the WebSocket of the
API. The first message is ``{"method", "path", "headers"}``, a line break, the body.
The answer is ``{"status", "type"}``, a line break, the body. Everything is passed to
the API on the loopback address, which checks it as if it came from any other client:
being able to connect gives no rights.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import Awaitable, Callable
from typing import Any, Protocol

import httpx
from websockets.asyncio.client import connect as ws_connect
from websockets.exceptions import ConnectionClosed, InvalidStatus

from jarvis_desktop.link.noise import MAX_MESSAGE, TAG_LEN, Cipher, NoiseError, respond

log = logging.getLogger(__name__)

HANDSHAKE_S = 10.0
REQUEST_S = 30.0  # a recording on a slow mobile connection
ANSWER_S = 90.0  # transcribing it, with several AI services to ask
MAX_REQUEST = 4 * 1024 * 1024 + 16 * 1024  # the longest recording and its headers
CHUNK = MAX_MESSAGE - TAG_LEN - 1
MORE, LAST = b"\x00", b"\x01"

# (method, path) a phone may use. The rest of the API is for this PC only.
ALLOWED = (
    ("GET", re.compile(r"/v1/(healthz|status|routines|approvals)")),
    ("GET", re.compile(r"/v1/tasks(\?limit=\d{1,3})?")),
    ("POST", re.compile(r"/v1/(pair|commands|stop|transcribe)")),
    ("WS", re.compile(r"/v1/ws")),
)
_HEADERS = frozenset({"authorization", "content-type", "accept"})


class Closed(Exception):
    """The other side is gone."""


class Pipe(Protocol):
    """Something that carries binary messages in order: a relay stream or a WebSocket."""

    async def send(self, data: bytes) -> None: ...
    async def recv(self) -> bytes: ...  # raises Closed


class Channel:
    def __init__(self, pipe: Pipe, reading: Cipher, writing: Cipher) -> None:
        self._pipe = pipe
        self._reading = reading
        self._writing = writing
        self._lock = asyncio.Lock()  # the pieces of one message stay together

    async def send(self, data: bytes) -> None:
        async with self._lock:
            for at in range(0, max(len(data), 1), CHUNK):
                last = LAST if at + CHUNK >= len(data) else MORE
                await self._pipe.send(self._writing.encrypt(last + data[at : at + CHUNK]))

    async def recv(self, limit: int = MAX_REQUEST) -> bytes:
        out = bytearray()
        while True:
            piece = self._reading.decrypt(await self._pipe.recv())
            out += piece[1:]
            if len(out) > limit:
                raise NoiseError("message too long")
            if piece[:1] == LAST:
                return bytes(out)
            if piece[:1] != MORE:
                raise NoiseError("unknown kind of message")


def pack(head: dict[str, Any], body: bytes = b"") -> bytes:
    return json.dumps(head, separators=(",", ":")).encode() + b"\n" + body


def unpack(message: bytes) -> tuple[dict[str, Any], bytes]:
    line, _, body = message.partition(b"\n")
    try:
        head = json.loads(line)
    except (ValueError, RecursionError):
        raise NoiseError("not a request") from None
    if not isinstance(head, dict):
        raise NoiseError("not a request")
    return head, body


def _request(head: dict[str, Any]) -> tuple[str, str, dict[str, str]] | None:
    """The parts of an allowed request, or None."""
    method, path, given = head.get("method"), head.get("path"), head.get("headers", {})
    if not isinstance(method, str) or not isinstance(path, str) or not isinstance(given, dict):
        return None
    if not any(method == m and p.fullmatch(path) for m, p in ALLOWED):
        return None
    headers = {
        k.lower(): v
        for k, v in given.items()
        if k.lower() in _HEADERS and isinstance(v, str) and v.isascii() and v.isprintable()
    }
    return method, path, headers


async def serve(
    pipe: Pipe, private: bytes, port: int, about: Callable[[], dict[str, Any]] = dict
) -> None:
    """Handle one connection from a phone, until it ends."""
    try:
        async with asyncio.timeout(HANDSHAKE_S):
            reply, reading, writing = respond(private, await pipe.recv())
            await pipe.send(reply)
        channel = Channel(pipe, reading, writing)
        # Only now is it certain that the phone is there and this is not a recording
        # of an earlier connection.
        async with asyncio.timeout(REQUEST_S):
            head, body = unpack(await channel.recv())
        request = _request(head)
        if request is None:
            await channel.send(pack({"status": 404, "type": "application/json"}, b"{}"))
            return
        method, path, headers = request
        if method == "WS":
            await _websocket(channel, port, path, headers, about)
        else:
            await channel.send(await _http(port, method, path, headers, body))
    except (NoiseError, Closed, TimeoutError) as e:
        # Never the content: only that a connection ended early.
        log.info("connection ended", extra={"fields": {"reason": str(e) or type(e).__name__}})


async def _http(port: int, method: str, path: str, headers: dict[str, str], body: bytes) -> bytes:
    try:
        async with httpx.AsyncClient(trust_env=False, timeout=ANSWER_S) as client:
            r = await client.request(
                method, f"http://127.0.0.1:{port}{path}", headers=headers, content=body
            )
    except httpx.HTTPError:
        return pack({"status": 502, "type": "application/json"}, b"{}")
    return pack({"status": r.status_code, "type": r.headers.get("content-type", "")}, r.content)


async def _websocket(
    channel: Channel,
    port: int,
    path: str,
    headers: dict[str, str],
    about: Callable[[], dict[str, Any]],
) -> None:
    auth = {k: v for k, v in headers.items() if k == "authorization"}
    try:
        async with ws_connect(
            f"ws://127.0.0.1:{port}{path}",
            additional_headers=auth,
            proxy=None,
            max_size=None,  # our own API, and a screenshot is large
            compression=None,
        ) as ws:
            await channel.send(pack({"status": 101, **about()}))

            async def up() -> None:
                while True:
                    await ws.send((await channel.recv(256 * 1024)).decode("utf-8", "replace"))

            async def down() -> None:
                async for message in ws:
                    await channel.send(message.encode() if isinstance(message, str) else message)

            await _first(up(), down())
    except InvalidStatus as e:
        await channel.send(pack({"status": e.response.status_code}))
    except (ConnectionClosed, OSError):
        raise Closed("the API closed the connection") from None


async def _first(*jobs: Awaitable[None]) -> None:
    """Run both directions until one ends; then end the other."""
    tasks = [asyncio.ensure_future(j) for j in jobs]
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for t in done:
            t.result()
    finally:
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
