"""Keeps this PC reachable: one connection out to the relay, and the direct way."""

from __future__ import annotations

import asyncio
import contextlib
import ipaddress
import logging
import random
import socket
import threading
import time
from typing import Any

from websockets.asyncio.client import ClientConnection
from websockets.asyncio.client import connect as ws_connect
from websockets.asyncio.server import ServerConnection
from websockets.asyncio.server import serve as ws_serve
from websockets.exceptions import ConnectionClosed, WebSocketException

from jarvis_desktop.link.channel import Closed, serve
from jarvis_desktop.link.frames import CLOSE, DATA, HEAD, OPEN, frame, parse
from jarvis_desktop.link.identity import Identity
from jarvis_desktop.link.noise import MAX_MESSAGE
from jarvis_desktop.proxy import proxy_for

log = logging.getLogger(__name__)

MAX_PHONES = 16  # connections at the same time, not paired phones
MAX_WAITING = 256  # messages of one phone; a recording of 4 MB is 64
LISTEN_AGAIN_S = 3.0  # when the port is taken
SEND_S = 60.0  # for one message, at most 64 KB
RETRY_S = (1, 2, 5, 10, 30, 60)
STEADY_S = 30  # a connection that lasted this long was a good one
DIRECT_PATH = "/link"


def ws_address(relay: str) -> str:
    return "ws" + relay.removeprefix("http")


class _ByName:
    """The addresses that belong to the name of this PC. Asking for them can take half a
    minute, on a Mac above all, and phones and the window wait for ``own_addresses``: so it
    is done on the side, and the answer counts from the next time on."""

    AGAIN_S, WAIT_S = 30.0, 0.3

    def __init__(self) -> None:
        self._found: list[str] = []
        self._next = 0.0
        self._asking: threading.Thread | None = None

    def __call__(self) -> list[str]:
        busy = self._asking is not None and self._asking.is_alive()
        if not busy and time.monotonic() >= self._next:
            self._next = time.monotonic() + self.AGAIN_S
            self._asking = threading.Thread(target=self._ask, name="jarvis-name", daemon=True)
            self._asking.start()
            self._asking.join(self.WAIT_S)
        return self._found

    def _ask(self) -> None:
        try:
            there = socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
        except (OSError, UnicodeError):  # a name that is not one for the network
            there = []
        self._found = [str(a[4][0]) for a in there]


_by_name = _ByName()


def own_addresses() -> list[str]:
    """This PC's addresses in the home network, the one used for the internet first."""
    found: list[str] = []
    with (
        contextlib.suppress(OSError),
        socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s,
    ):
        s.connect(("192.0.2.1", 9))  # sends nothing: only asks which way it would go
        found.append(s.getsockname()[0])
    found += _by_name()
    usable = [a for a in dict.fromkeys(found) if _is_home_address(a)]
    return usable[:3]


def _is_home_address(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    return ip.is_private and not ip.is_loopback and not ip.is_link_local


async def _give(ws: ServerConnection | ClientConnection, data: bytes) -> None:
    """Send, but not for ever: an app that the phone froze keeps its connection and takes
    nothing, and the pings that should notice it wait behind the same message."""
    try:
        async with asyncio.timeout(SEND_S):
            await ws.send(data)
    except ConnectionClosed:
        raise Closed("connection closed") from None
    except TimeoutError:
        ws.transport.abort()
        raise Closed("nobody takes the messages") from None


class _SocketPipe:
    """A phone that is connected directly."""

    def __init__(self, ws: ServerConnection) -> None:
        self._ws = ws

    async def send(self, data: bytes) -> None:
        await _give(self._ws, data)

    async def recv(self) -> bytes:
        try:
            message = await self._ws.recv()
        except ConnectionClosed:
            raise Closed("connection closed") from None
        if isinstance(message, str):
            raise Closed("not a JARVIS app")
        return message


class _RelayPipe:
    """A phone that is connected through the relay."""

    def __init__(self, ws: ClientConnection, phone: int) -> None:
        self._ws = ws
        self._phone = phone
        self._waiting: asyncio.Queue[bytes | None] = asyncio.Queue()

    def arrived(self, data: bytes | None) -> bool:
        """False when the phone sends faster than JARVIS can work it off."""
        if data is not None and self._waiting.qsize() >= MAX_WAITING:
            return False
        self._waiting.put_nowait(data)
        return True

    async def send(self, data: bytes) -> None:
        await _give(self._ws, frame(DATA, self._phone, data))

    async def recv(self) -> bytes:
        data = await self._waiting.get()
        if data is None:
            raise Closed("the phone left")
        return data


class LinkService:
    """Runs in its own thread, so sealing a screenshot never holds up the API."""

    # Every network card. Whoever connects can say nothing before the sealed channel
    # stands, and for that they need the key from the QR code.
    listen_on = "0.0.0.0"  # noqa: S104

    def __init__(self, identity: Identity, api: str, relay: str = "", direct_port: int = 0) -> None:
        self.identity = identity
        self.api = api  # where the API of this JARVIS listens
        self.relay = relay
        self.direct_port = direct_port  # 0: do not listen in the home network
        self.relay_online = False
        self.direct_online = False
        self._loop: asyncio.AbstractEventLoop | None = None
        self._main: asyncio.Task[None] | None = None
        self._thread: threading.Thread | None = None
        self._stopped = False
        self._connections = 0

    # --- what the window and the QR code need ----------------------------------
    @property
    def online(self) -> bool:
        return self.relay_online or self.direct_online

    def direct_addresses(self) -> list[str]:
        if not self.direct_online:
            return []
        return [f"{a}:{self.direct_port}" for a in own_addresses()]

    def _about(self) -> dict[str, Any]:
        """Sent with each new connection: this PC's address may have changed."""
        return {"direct": self.direct_addresses()}

    # --- life ------------------------------------------------------------------
    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="jarvis-link", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        with contextlib.suppress(asyncio.CancelledError):
            asyncio.run(self._serve())

    async def _serve(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._main = asyncio.current_task()
        if self._stopped:  # before there was anything to cancel
            return
        async with asyncio.TaskGroup() as jobs:
            if self.relay:
                jobs.create_task(self._stay_at_relay())
            if self.direct_port:
                jobs.create_task(self._listen())

    def stop(self) -> None:
        self._stopped = True
        loop, main, thread = self._loop, self._main, self._thread
        if loop is not None and main is not None and not loop.is_closed():
            with contextlib.suppress(RuntimeError):  # ended by itself just now
                loop.call_soon_threadsafe(main.cancel)
        if thread is not None:
            thread.join(timeout=5)

    async def _handle(self, pipe: _SocketPipe | _RelayPipe) -> None:
        if self._connections >= MAX_PHONES:
            return
        self._connections += 1
        try:
            await serve(pipe, self.identity.private, self.api, self._about)
        except Exception:
            log.exception("connection failed")
        finally:
            self._connections -= 1

    # --- through the relay -----------------------------------------------------
    async def _stay_at_relay(self) -> None:
        attempt = 0
        while True:
            since: float | None = None
            try:
                async with ws_connect(
                    f"{ws_address(self.relay)}/v1/host/{self.identity.room}",
                    additional_headers={"Authorization": f"Bearer {self.identity.relay_secret}"},
                    # Twice the head: relays before 0.10.1 pass messages that are a little
                    # too long, and that must not end the connection of every phone.
                    max_size=MAX_MESSAGE + 2 * HEAD,
                    proxy=proxy_for(self.relay),
                    compression=None,  # sealed bytes do not get smaller
                    ping_interval=25,
                    ping_timeout=20,
                    open_timeout=15,
                ) as ws:
                    log.info("connected to the relay")
                    self.relay_online = True
                    since = time.monotonic()
                    await self._at_relay(ws)
            except (OSError, TimeoutError, WebSocketException) as e:
                log.info("no relay", extra={"fields": {"reason": type(e).__name__}})
            except Exception:  # nothing may end this for good: no phone could connect
                log.exception("the connection to the relay failed")
            finally:
                self.relay_online = False
            # One that hangs up at once is not asked every second for ever.
            if since is not None and time.monotonic() - since >= STEADY_S:
                attempt = 0
            wait = RETRY_S[min(attempt, len(RETRY_S) - 1)]
            attempt += 1
            # Not all PCs at the same moment when the relay comes back.
            await asyncio.sleep(wait * random.uniform(0.7, 1.3))  # noqa: S311

    async def _at_relay(self, ws: ClientConnection) -> None:
        phones: dict[int, tuple[_RelayPipe, asyncio.Task[None]]] = {}

        async def one(phone: int, pipe: _RelayPipe) -> None:
            try:
                await self._handle(pipe)
            finally:
                phones.pop(phone, None)
                with contextlib.suppress(ConnectionClosed):
                    await ws.send(frame(CLOSE, phone))

        try:
            async for message in ws:
                got = parse(message) if isinstance(message, bytes) else None
                if got is None:
                    continue
                kind, phone, data = got
                if kind == OPEN and phone not in phones:
                    pipe = _RelayPipe(ws, phone)
                    phones[phone] = (pipe, asyncio.create_task(one(phone, pipe)))
                elif phone in phones:
                    pipe, task = phones[phone]
                    if kind == CLOSE:
                        pipe.arrived(None)
                    elif kind == DATA and not pipe.arrived(data):
                        task.cancel()
        finally:
            tasks = [t for _, t in phones.values()]
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    # --- directly, on the same Wi-Fi -------------------------------------------
    async def _listen(self) -> None:
        async def phone(ws: ServerConnection) -> None:
            if ws.request is not None and ws.request.path == DIRECT_PATH:
                await self._handle(_SocketPipe(ws))

        told = False
        while True:
            try:
                async with ws_serve(
                    phone,
                    self.listen_on,
                    self.direct_port,
                    max_size=MAX_MESSAGE,
                    compression=None,
                    open_timeout=10,
                    server_header=None,
                ):
                    self.direct_online = True
                    await asyncio.Future()
            except OSError as e:
                # Another program has the port, perhaps only for a moment.
                if not told:
                    log.warning("no direct connection", extra={"fields": {"reason": str(e)}})
                    told = True
            finally:
                self.direct_online = False
            await asyncio.sleep(LISTEN_AGAIN_S)
