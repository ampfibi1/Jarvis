"""The built-in connection: the sealed channel, the relay, and attempts to break them."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import random
import socket
import threading
import time
from collections.abc import AsyncIterator, Callable, Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from websockets.asyncio.client import ClientConnection
from websockets.asyncio.client import connect as ws_connect
from websockets.asyncio.server import serve as ws_serve
from websockets.exceptions import ConnectionClosed

from jarvis_desktop.config import Settings
from jarvis_desktop.link import relay as relay_module
from jarvis_desktop.link import service
from jarvis_desktop.link.channel import CHUNK, Channel, Closed, _request, pack, unpack
from jarvis_desktop.link.frames import CLOSE, DATA, HEAD, OPEN, frame, parse
from jarvis_desktop.link.identity import Identity, load_identity, room_of
from jarvis_desktop.link.noise import (
    MAX_MESSAGE,
    Cipher,
    Initiator,
    NoiseError,
    public_key,
    respond,
)

# --- the encryption ----------------------------------------------------------------

# From the vectors of the cacophony project, which other Noise libraries test against.
VECTOR = {
    "prologue": "4a6f686e2047616c74",
    "e": "893e28b9dc6ca8d611ab664754b8ceb7bac5117349a4439a6b0569da977c464a",
    "s": "4a3acbfdb163dec651dfa3194dece676d437029c62a408b4c5ea9114246e4893",
    "s_public": "31e0303fd6418d2f8c0e78b91f22e8caed0fbe48656dcf4767e4834f701b8f62",
    "re": "bbdb4cdbd309f1a1f2e1456967fe288cadd6f712d65dc7b7793d5e63da6b375b",
}
MESSAGES = [
    (
        "4c756477696720766f6e204d69736573",
        "ca35def5ae56cec33dc2036731ab14896bc4c75dbb07a61f879f8e3afa4c7944"
        "8134d00711fdb390a0d178fa008f6d47d2891e5ea18ae136c3b4c23ac384efb0",
    ),
    (
        "4d757272617920526f746862617264",
        "95ebc60d2b1fa672c1f46a8aa265ef51bfe38e7ccb39ec5be34069f144808843"
        "8ea16e3701bc0d77744f117bee22451c9afa7f4cdbbcff00c04a8ee0913c88",
    ),
    ("462e20412e20486179656b", "a62de29ce27cb80245d440d986ed816c156e9d757d7008df2198b0"),
    ("4361726c204d656e676572", "174a35f11c689f4530d7208618e0564ae12f2f50ba8eb4df5382ff"),
]


def test_official_noise_vector() -> None:
    v = {k: bytes.fromhex(x) for k, x in VECTOR.items()}
    m = [(bytes.fromhex(p), bytes.fromhex(c)) for p, c in MESSAGES]
    assert public_key(v["s"]) == v["s_public"]
    phone = Initiator(v["s_public"], m[0][0], ephemeral=v["e"], prologue=v["prologue"])
    assert phone.hello == m[0][1]
    reply, reading, writing = respond(
        v["s"], phone.hello, m[1][0], ephemeral=v["re"], prologue=v["prologue"]
    )
    assert reply == m[1][1]
    payload, phone_reading, phone_writing = phone.finish(reply)
    assert payload == m[1][0]
    assert phone_writing.encrypt(m[2][0]) == m[2][1]
    assert reading.decrypt(m[2][1]) == m[2][0]
    assert writing.encrypt(m[3][0]) == m[3][1]
    assert phone_reading.decrypt(m[3][1]) == m[3][0]


def test_wrong_key_changed_and_repeated_messages_are_refused() -> None:
    pc, other = b"\x01" * 32, b"\x02" * 32
    with pytest.raises(NoiseError):  # somebody who does not know this PC's key
        respond(pc, Initiator(public_key(other)).hello)
    phone = Initiator(public_key(pc))
    with pytest.raises(NoiseError):  # somebody who poses as this PC
        phone.finish(respond(other, Initiator(public_key(other)).hello)[0])
    with pytest.raises(NoiseError):
        respond(pc, bytes(48))  # an all-zero key gives a secret everybody knows

    phone = Initiator(public_key(pc))
    reply, reading, _ = respond(pc, phone.hello)
    _, _, writing = phone.finish(reply)
    first, second = writing.encrypt(b"one"), writing.encrypt(b"two")
    changed = bytes([first[0] ^ 1]) + first[1:]
    with pytest.raises(NoiseError):
        Cipher(b"\x00" * 32).decrypt(first)
    assert reading.decrypt(first) == b"one"
    for bad in (first, changed):  # repeated, changed
        with pytest.raises(NoiseError):
            reading.decrypt(bad)
    del second


class _Wire:
    """Two ends of a cable in memory."""

    def __init__(self) -> None:
        self.box: asyncio.Queue[bytes] = asyncio.Queue()

    async def send(self, data: bytes) -> None:
        await self.box.put(data)

    async def recv(self) -> bytes:
        return await self.box.get()


@pytest.mark.parametrize("size", [0, 1, CHUNK - 1, CHUNK, CHUNK + 1, 3 * CHUNK + 7])
def test_long_messages_are_split_and_joined(size: int) -> None:
    async def go() -> None:
        wire, data = _Wire(), os.urandom(size)
        a = Channel(wire, Cipher(b"r" * 32), Cipher(b"k" * 32))
        b = Channel(wire, Cipher(b"k" * 32), Cipher(b"w" * 32))
        await a.send(data)
        assert all(len(m) <= 65535 for m in wire.box._queue)  # type: ignore[attr-defined]
        assert await b.recv() == data

    asyncio.run(go())


def test_a_message_has_a_limit() -> None:
    async def go() -> None:
        wire = _Wire()
        await Channel(wire, Cipher(b"r" * 32), Cipher(b"k" * 32)).send(bytes(200_000))
        with pytest.raises(NoiseError):
            await Channel(wire, Cipher(b"k" * 32), Cipher(b"w" * 32)).recv(100_000)

    asyncio.run(go())


def test_only_the_phones_part_of_the_api() -> None:
    def ask(method: Any, path: Any, headers: Any = None) -> Any:
        return _request({"method": method, "path": path, "headers": headers or {}})

    assert ask("POST", "/v1/pair") and ask("GET", "/v1/tasks?limit=20") and ask("WS", "/v1/ws")
    assert ask("GET", "/v1/simple") and not ask("GET", "/v1/simple/x")
    for method, path in (
        ("GET", "/v1/devices"),
        ("POST", "/v1/pairing/start"),
        ("GET", "/v1/memories"),
        ("GET", "/v1/tasks/../devices"),
        ("GET", "/v1/status/../devices"),
        ("POST", "/v1/pair\r\nX: y"),
        ("GET", "//evil.example/v1/status"),
        ("DELETE", "/v1/tasks"),
        (None, "/v1/status"),
        ("GET", 5),
    ):
        assert ask(method, path) is None, path
    # A phone cannot pretend to be another host or a browser page.
    _, _, headers = ask(
        "GET", "/v1/status", {"Host": "x", "Origin": "y", "Authorization": "z", "Accept": "a\r\nb"}
    )
    assert headers == {"authorization": "z"}


def test_identity_is_kept_and_room_follows_the_secret(tmp_path: Path) -> None:
    first = load_identity(tmp_path)
    assert load_identity(tmp_path) == first
    assert first.room == room_of(first.relay_secret) and len(first.room) == 22
    assert "relay_secret" not in repr(first) and "private" not in repr(first)
    (tmp_path / "link.json").write_text("{broken", encoding="ascii")
    assert load_identity(tmp_path) != first


def test_frames() -> None:
    assert parse(frame(DATA, 7, b"x")) == (DATA, 7, b"x")
    assert parse(b"\x02\x00") is None and parse(b"\x09" + bytes(4)) is None


# --- everything together, through a relay --------------------------------------------


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _free_pair() -> int:
    """A port with a free one after it, which the direct connection takes. Not one that
    the system gives to outgoing connections: the next of those would take it first."""
    while True:
        port = random.randrange(20_000, 32_000)  # noqa: S311
        with contextlib.suppress(OSError), socket.socket() as one, socket.socket() as two:
            one.bind(("127.0.0.1", port))
            two.bind(("127.0.0.1", port + 1))
            return port


@pytest.fixture(scope="module")
def relay() -> Iterator[str]:
    """Our own relay, or the one at JARVIS_TEST_RELAY (relay/ under `wrangler dev`)."""
    if given := os.environ.get("JARVIS_TEST_RELAY"):
        yield given
        return
    port = _free_port()
    loop = asyncio.new_event_loop()
    ready = threading.Event()

    async def run() -> None:
        async with await relay_module.start("127.0.0.1", port):
            ready.set()
            await stop.wait()

    stop = asyncio.Event()
    thread = threading.Thread(target=lambda: loop.run_until_complete(run()), daemon=True)
    thread.start()
    assert ready.wait(5)
    yield f"http://127.0.0.1:{port}"
    loop.call_soon_threadsafe(stop.set)
    thread.join(5)


def _until(what: Callable[[], bool], seconds: float = 10) -> None:
    end = time.monotonic() + seconds
    while not what():
        assert time.monotonic() < end, "took too long"
        time.sleep(0.02)


@pytest.fixture
def pc(relay: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    """The agent with an invented desktop, reachable through the relay and directly."""
    from jarvis_desktop.runtime import Runtime

    monkeypatch.setattr("jarvis_desktop.security.secrets.get_api_keys", dict)
    # Not on the network cards: Windows would ask the person at this PC.
    monkeypatch.setattr(service.LinkService, "listen_on", "127.0.0.1")
    settings = Settings(data_dir=tmp_path, port=_free_pair(), relay=relay, direct=True)
    runtime = Runtime(settings, use_fake=True)
    runtime.state.auth_failure_delay_s = 0
    thread = threading.Thread(target=runtime.run, daemon=True)
    thread.start()
    _until(lambda: runtime.link.relay_online and runtime.link.direct_online)
    _until(lambda: bool(runtime.server.started))
    yield runtime
    runtime.request_exit()
    thread.join(10)
    assert not thread.is_alive()


def test_waits_for_a_port_that_another_program_has(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(service.LinkService, "listen_on", "127.0.0.1")
    monkeypatch.setattr(service, "LISTEN_AGAIN_S", 0.05)
    with socket.socket() as other:
        other.bind(("127.0.0.1", 0))
        other.listen()
        link = service.LinkService(
            Identity(b"\x01" * 32, "s" * 43), "127.0.0.1:1", direct_port=other.getsockname()[1]
        )
        link.start()
        time.sleep(0.4)
        assert not link.direct_online
    try:
        _until(lambda: link.direct_online)
    finally:
        link.stop()
    assert not link.direct_online


def test_a_slow_lookup_of_the_own_name_holds_nothing_up(monkeypatch: pytest.MonkeyPatch) -> None:
    """A Mac can take half a minute for it, in some networks."""
    answer = threading.Event()

    def slowly(*_args: Any) -> list[Any]:
        answer.wait(20)
        return [(0, 0, 0, "", ("192.168.77.5", 0)), (0, 0, 0, "", ("127.0.1.1", 0))]

    monkeypatch.setattr(service, "_by_name", service._ByName())
    monkeypatch.setattr(service.socket, "getaddrinfo", slowly)
    before = time.monotonic()
    for _ in range(5):
        assert "192.168.77.5" not in service.own_addresses()
    assert time.monotonic() - before < 2
    answer.set()
    _until(lambda: "192.168.77.5" in service.own_addresses())
    assert "127.0.1.1" not in service.own_addresses()


class _Phone:
    """The app's side: apps/mobile/src/services/link."""

    def __init__(self, ws: ClientConnection) -> None:
        self.ws = ws
        self.channel: Channel | None = None

    async def send(self, data: bytes) -> None:
        await self.ws.send(data)

    async def recv(self) -> bytes:
        try:
            data = await self.ws.recv()
        except ConnectionClosed:
            raise Closed("closed") from None
        assert isinstance(data, bytes)
        return data

    async def begin(self, key: bytes) -> Channel:
        start = Initiator(key)
        await self.send(start.hello)
        _, reading, writing = start.finish(await self.recv())
        self.channel = Channel(self, reading, writing)
        return self.channel


def _addresses(runtime: Any) -> dict[str, str]:
    link = runtime.link
    relay = service.ws_address(link.relay)
    return {
        "relay": f"{relay}/v1/phone/{link.identity.room}",
        "direct": f"ws://127.0.0.1:{link.direct_port}/link",
    }


async def _ask(
    runtime: Any, way: str, method: str, path: str, body: bytes = b"", **headers: str
) -> tuple[dict[str, Any], bytes]:
    async with ws_connect(_addresses(runtime)[way], max_size=None, compression=None) as ws:
        channel = await _Phone(ws).begin(runtime.link.identity.public)
        await channel.send(pack({"method": method, "path": path, "headers": headers}, body))
        return unpack(await channel.recv())


async def _pair(runtime: Any, way: str) -> str:
    code, _ = runtime.state.devices.start_pairing()
    head, body = await _ask(
        runtime,
        way,
        "POST",
        "/v1/pair",
        json.dumps({"code": code, "device_name": "Test phone"}).encode(),
        **{"content-type": "application/json"},
    )
    assert head["status"] == 200, body
    got = json.loads(body)
    return f"Bearer {got['device_id']}.{got['device_secret']}"


@pytest.mark.parametrize("way", ["relay", "direct"])
def test_pair_then_control(pc: Any, way: str) -> None:
    async def go() -> None:
        auth = await _pair(pc, way)
        head, body = await _ask(pc, way, "GET", "/v1/tasks?limit=5", authorization=auth)
        assert head["status"] == 200 and json.loads(body) == {"tasks": []}

        async with ws_connect(_addresses(pc)[way], max_size=None, compression=None) as ws:
            channel = await _Phone(ws).begin(pc.link.identity.public)
            await channel.send(
                pack({"method": "WS", "path": "/v1/ws", "headers": {"Authorization": auth}})
            )
            head, _ = unpack(await channel.recv())
            assert head["status"] == 101 and "direct" in head
            await channel.send(json.dumps({"type": "hello", "last_seq": None}).encode())
            assert json.loads(await channel.recv())["type"] == "hello_ok"

            # STOP over a second connection, while the first one is open.
            head, _ = await _ask(pc, way, "POST", "/v1/stop", authorization=auth)
            assert head["status"] == 200 and pc.executor.kill.tripped
            assert json.loads(await channel.recv())["type"] == "stopped"

            # Removed on the PC: the open connection ends, and no new one is accepted.
            device = auth.removeprefix("Bearer ").partition(".")[0]
            assert pc.state.devices.revoke(device)
            loop = pc.state.loop
            loop.call_soon_threadsafe(pc.state.hub.close_device, device)
            with pytest.raises(Closed):
                while True:
                    await asyncio.wait_for(channel.recv(), 5)
        head, _ = await _ask(pc, way, "GET", "/v1/tasks", authorization=auth)
        assert head["status"] == 401

    asyncio.run(go())


@pytest.mark.parametrize("way", ["relay", "direct"])
def test_large_messages_pass(pc: Any, way: str) -> None:
    async def go() -> None:
        auth = await _pair(pc, way)
        head, body = await _ask(
            pc,
            way,
            "POST",
            "/v1/transcribe",
            os.urandom(3_500_000),
            authorization=auth,
            **{"content-type": "audio/mp4"},
        )
        # It arrived whole: the only thing missing is an AI key.
        assert (head["status"], json.loads(body)["payload"]["code"]) == (503, "PLANNER_UNAVAILABLE")

    asyncio.run(go())


@pytest.mark.parametrize("way", ["relay", "direct"])
def test_connecting_gives_no_rights(pc: Any, way: str) -> None:
    async def go() -> None:
        for auth in ("", "Bearer nonsense", f"Bearer {'a' * 16}.{'b' * 43}"):
            head, _ = await _ask(pc, way, "GET", "/v1/tasks", authorization=auth)
            assert head["status"] == 401
            head, _ = await _ask(pc, way, "WS", "/v1/ws", authorization=auth)
            assert head["status"] == 403
        for path in ("/v1/devices", "/v1/pairing/start", "/docs", "/"):
            head, _ = await _ask(pc, way, "GET", path)
            assert head["status"] == 404
        auth = await _pair(pc, way)
        head, _ = await _ask(pc, way, "GET", "/v1/devices", authorization=auth)
        assert head["status"] == 404

    asyncio.run(go())


@pytest.mark.parametrize("way", ["relay", "direct"])
def test_strangers_learn_nothing(pc: Any, way: str) -> None:
    async def go() -> None:
        address = _addresses(pc)[way]
        stranger = Initiator(public_key(b"\x05" * 32)).hello
        for first in (stranger, b"", b"GET / HTTP/1.1", os.urandom(200)):
            async with ws_connect(address, compression=None) as ws:
                await ws.send(first)
                with pytest.raises(ConnectionClosed):
                    await asyncio.wait_for(ws.recv(), 5)

        # Somebody on the way records a whole connection and plays it again.
        auth = await _pair(pc, way)
        recorded: list[bytes] = []
        async with ws_connect(address, max_size=None, compression=None) as ws:
            phone = _Phone(ws)
            original = phone.send

            async def record(data: bytes) -> None:
                recorded.append(data)
                await original(data)

            phone.send = record  # type: ignore[method-assign]
            channel = await phone.begin(pc.link.identity.public)
            await channel.send(
                pack({"method": "POST", "path": "/v1/stop", "headers": {"Authorization": auth}})
            )
            assert unpack(await channel.recv())[0]["status"] == 200
        assert not any(auth.encode() in m or b"/v1/stop" in m for m in recorded)
        pc.executor.resume()
        async with ws_connect(address, max_size=None, compression=None) as ws:
            for m in recorded:
                await ws.send(m)
            assert isinstance(await ws.recv(), bytes)  # the PC's half of the greeting
            with pytest.raises(ConnectionClosed):
                await asyncio.wait_for(ws.recv(), 5)
        assert not pc.executor.kill.tripped

    asyncio.run(go())


# --- the relay's own rules ---------------------------------------------------------


async def _frames(ws: ClientConnection) -> AsyncIterator[tuple[int, int, bytes]]:
    async for m in ws:
        assert isinstance(m, bytes)
        got = parse(m)
        assert got is not None
        yield got


def _host(relay: str, me: Identity, secret: str | None = None) -> Any:
    return ws_connect(
        f"{service.ws_address(relay)}/v1/host/{me.room}",
        additional_headers={"Authorization": f"Bearer {secret or me.relay_secret}"},
    )


async def _refused(connection: Any) -> bool:
    """Closed at once, or not even opened."""
    try:
        async with connection as ws:
            await asyncio.wait_for(ws.recv(), 5)
    except TimeoutError:
        return False
    except Exception:
        return True
    return False


def test_relay_rooms(relay: str, tmp_path: Path) -> None:
    me = load_identity(tmp_path)

    async def go() -> None:
        phone_address = f"{service.ws_address(relay)}/v1/phone/{me.room}"
        assert await _refused(ws_connect(phone_address))  # nobody home
        assert await _refused(_host(relay, me, "x" * 43))  # somebody else's room
        assert await _refused(ws_connect(f"{service.ws_address(relay)}/v1/host/short"))

        async with _host(relay, me) as pc:
            frames = _frames(pc)
            async with ws_connect(phone_address) as a, ws_connect(phone_address) as b:
                _, first, _ = await anext(frames)
                _, second, _ = await anext(frames)
                assert first != second
                await a.send(b"from a")
                kind, who, data = await anext(frames)
                assert (kind, data) == (DATA, b"from a")
                # The answer goes to that phone alone.
                await pc.send(frame(DATA, who, b"to a"))
                assert await a.recv() == b"to a"
                other = second if who == first else first
                await b.send(b"from b")  # as every phone does first
                assert await anext(frames) == (DATA, other, b"from b")
                await pc.send(frame(CLOSE, other))
                with pytest.raises(ConnectionClosed):
                    await asyncio.wait_for(b.recv(), 5)
            assert (await anext(frames))[0] == CLOSE

            # The PC connects again before the relay noticed that it was gone.
            async with _host(relay, me) as again, ws_connect(phone_address) as c:
                await c.send(b"hello")
                fresh = _frames(again)
                assert (await anext(fresh))[0] == OPEN
                assert (await anext(fresh))[2] == b"hello"

    asyncio.run(go())


def test_relay_limits_phones(relay: str, tmp_path: Path) -> None:
    me = load_identity(tmp_path)

    async def go() -> None:
        address = f"{service.ws_address(relay)}/v1/phone/{me.room}"
        async with _host(relay, me):
            phones = [await ws_connect(address) for _ in range(relay_module.MAX_PHONES)]
            try:
                assert await _refused(ws_connect(address))
            finally:
                for p in phones:
                    await p.close()

    asyncio.run(go())


def test_online_page_can_heal_after_an_update() -> None:
    """A file that is missing for a moment comes as the start page; it must not be kept."""
    source = (Path(__file__).parents[3] / "relay" / "site.mjs").read_text(encoding="utf-8")
    assert "Content-Security-Policy" in source and "immutable" not in source


def test_relay_does_not_wait_for_connections_that_are_dead(tmp_path: Path) -> None:
    """Saying goodbye to a PC or phone that vanished takes ten seconds."""
    me = load_identity(tmp_path)
    got: list[bytes] = []

    class Dead:
        async def close(self, *_: Any) -> None:
            await asyncio.sleep(30)

        async def send(self, data: bytes) -> None:
            got.append(data)

    class Again(Dead):
        async def __aiter__(self) -> Any:
            relay.rooms[me.room].phones.update({1: gone, 2: there})
            yield frame(CLOSE, 1)
            yield frame(DATA, 2, b"hello")
            await asyncio.sleep(0)

    relay = relay_module.Relay()
    dead: Any = Dead()
    gone, there = relay_module._Phone(dead), relay_module._Phone(dead)
    relay.rooms[me.room] = relay_module._Room(dead, {1: relay_module._Phone(dead)})

    async def go() -> None:
        jobs = [asyncio.create_task(p.deliver()) for p in (gone, there)]
        again: Any = Again()
        await asyncio.wait_for(relay._host(again, me.room, f"Bearer {me.relay_secret}"), 2)
        for job in jobs:
            job.cancel()

    asyncio.run(go())
    assert got == [b"hello"] and not relay.rooms


def test_a_phone_that_stops_reading_holds_up_nobody_else(tmp_path: Path) -> None:
    """It left the Wi-Fi in the middle of a picture, for example."""
    me = load_identity(tmp_path)

    async def go() -> None:
        async with await relay_module.start("127.0.0.1", 0) as server:
            relay = f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}"
            address = f"{service.ws_address(relay)}/v1/phone/{me.room}"
            async with _host(relay, me) as pc:
                frames = _frames(pc)
                gone = await ws_connect(address, max_queue=1, compression=None)
                _, first, _ = await anext(frames)
                async with ws_connect(address) as other:
                    _, second, _ = await anext(frames)

                    async def picture() -> None:
                        for _ in range(500):
                            await pc.send(frame(DATA, first, bytes(60_000)))
                        await pc.send(frame(DATA, second, b"for you"))

                    sending = asyncio.create_task(picture())
                    try:
                        assert await asyncio.wait_for(other.recv(), 8) == b"for you"
                        # The one that is too slow is let go, and the PC is told.
                        assert await asyncio.wait_for(anext(frames), 15) == (CLOSE, first, b"")
                    finally:
                        sending.cancel()
                        gone.transport.abort()

    asyncio.run(go())


def test_a_phone_that_takes_nothing_for_a_minute_is_let_go(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(relay_module, "SEND_S", 0.05)
    cut: list[bool] = []

    class Stuck:
        transport = SimpleNamespace(abort=lambda: cut.append(True))

        async def send(self, _data: bytes) -> None:
            await asyncio.sleep(30)

        async def close(self, *_: Any) -> None:
            assert cut

    async def go() -> None:
        stuck: Any = Stuck()
        phone = relay_module._Phone(stuck)
        phone.waiting.put_nowait(b"hello")
        await asyncio.wait_for(phone.deliver(), 5)

    asyncio.run(go())
    assert cut == [True]


@pytest.mark.parametrize("kind", ["phone", "relay"])
def test_the_pc_lets_go_of_a_connection_that_takes_nothing(
    monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    """An app that Android froze: the connection stands, but nobody reads."""
    monkeypatch.setattr(service, "SEND_S", 0.5, raising=False)

    async def go() -> None:
        ended = asyncio.Event()

        async def pc(ws: Any) -> None:
            pipe: Any = service._SocketPipe(ws) if kind == "phone" else service._RelayPipe(ws, 1)
            with pytest.raises(service.Closed):
                for _ in range(500):
                    await pipe.send(bytes(60_000))
            ended.set()

        async with ws_serve(pc, "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            frozen = await ws_connect(f"ws://127.0.0.1:{port}", max_queue=1, compression=None)
            try:
                await asyncio.wait_for(ended.wait(), 8)
            finally:
                frozen.transport.abort()

    asyncio.run(go())


def test_the_last_words_arrive_before_the_goodbye(tmp_path: Path) -> None:
    me = load_identity(tmp_path)

    async def go() -> None:
        async with await relay_module.start("127.0.0.1", 0) as server:
            relay = f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}"
            async with (
                _host(relay, me) as pc,
                ws_connect(f"{service.ws_address(relay)}/v1/phone/{me.room}") as phone,
            ):
                _, number, _ = await anext(_frames(pc))
                for n in range(50):
                    await pc.send(frame(DATA, number, bytes([n]) * 60_000))
                await pc.send(frame(CLOSE, number))
                got = [m[0] async for m in phone]
                assert got == list(range(50)) and phone.close_code == 1000

    asyncio.run(go())


@pytest.mark.parametrize("too_much", [1, HEAD])
def test_a_message_that_is_too_long_ends_only_its_own_phone(pc: Any, too_much: int) -> None:
    async def go() -> None:
        address = _addresses(pc)["relay"]
        async with (
            ws_connect(address, compression=None) as good,
            ws_connect(address, compression=None) as bad,
        ):
            channel = await _Phone(good).begin(pc.link.identity.public)
            await bad.send(bytes(MAX_MESSAGE + too_much))
            with pytest.raises(ConnectionClosed):
                await asyncio.wait_for(bad.recv(), 5)
            await channel.send(pack({"method": "GET", "path": "/v1/healthz", "headers": {}}))
            head, _ = unpack(await asyncio.wait_for(channel.recv(), 5))
            assert head["status"] == 200

    asyncio.run(go())


def test_pc_stays_at_a_relay_that_passes_too_long_messages(tmp_path: Path) -> None:
    """As the relay does that is online since 0.9."""
    connections = 0
    closed: list[int] = []

    async def a_relay(ws: Any) -> None:
        nonlocal connections
        connections += 1
        await ws.send(frame(OPEN, 7))
        await ws.send(frame(DATA, 7, bytes(MAX_MESSAGE + HEAD)))
        async for message in ws:
            got = parse(message)
            assert got is not None
            closed.append(got[1] if got[0] == CLOSE else -1)

    async def go() -> None:
        async with ws_serve(a_relay, "127.0.0.1", 0) as server:
            port = next(iter(server.sockets)).getsockname()[1]
            link = service.LinkService(
                load_identity(tmp_path), "127.0.0.1:1", relay=f"http://127.0.0.1:{port}"
            )
            link.start()
            try:
                await asyncio.to_thread(_until, lambda: bool(closed) or connections > 1)
                assert (closed, connections, link.relay_online) == ([7], 1, True)
            finally:
                await asyncio.to_thread(link.stop)

    asyncio.run(go())


def test_a_relay_that_hangs_up_at_once_is_asked_less_and_less(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    connections = 0
    monkeypatch.setattr(service, "RETRY_S", (0.01, 0.01, 30))

    async def a_relay(_ws: Any) -> None:
        nonlocal connections
        connections += 1

    async def go() -> None:
        async with ws_serve(a_relay, "127.0.0.1", 0) as server:
            port = next(iter(server.sockets)).getsockname()[1]
            link = service.LinkService(
                load_identity(tmp_path), "127.0.0.1:1", relay=f"http://127.0.0.1:{port}"
            )
            link.start()
            await asyncio.sleep(1)
            await asyncio.to_thread(link.stop)

    asyncio.run(go())
    assert connections == 3


def test_a_link_stopped_right_after_its_start_does_not_run_on(tmp_path: Path) -> None:
    link = service.LinkService(
        load_identity(tmp_path), "127.0.0.1:1", relay="http://127.0.0.1:9", direct_port=0
    )
    link.start()
    link.stop()
    thread = link._thread
    assert thread is not None
    try:
        assert not thread.is_alive()
    finally:
        link.stop()  # it has its loop by now
