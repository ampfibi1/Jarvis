"""The live picture: an answer when the screen changes, with only the part that changed."""

from __future__ import annotations

import asyncio
import base64
import io
import time

import pytest
from PIL import Image
from test_remote import local, phone, provider, recv_until, rstate  # noqa: F401

from conftest import envelope
from jarvis_desktop.tools import live
from jarvis_desktop.tools.fake import FakeDesktopAdapter
from jarvis_desktop.tools.live import LiveScreen


@pytest.fixture(autouse=True)
def quick(monkeypatch) -> None:
    monkeypatch.setattr(live, "WAIT_S", 0.2)
    monkeypatch.setattr(live, "GAP_S", 0.0)
    monkeypatch.setattr(live, "LOOK_S", (0.01, 0.01))


@pytest.fixture
def pc() -> FakeDesktopAdapter:
    return FakeDesktopAdapter()


def ask(screen: LiveScreen, pc: FakeDesktopAdapter, after: int, width: int = 640):
    return asyncio.run(screen.next(pc, 1, width, after))


def opened(data: bytes) -> Image.Image:
    return Image.open(io.BytesIO(data)).convert("RGB")


def test_first_the_whole_picture_then_nothing_until_something_changes(pc) -> None:
    screen = LiveScreen()
    first = ask(screen, pc, 0)
    assert "part" not in first and opened(first["data"]).size == (640, 360)
    assert ask(screen, pc, first["id"]) is None


def test_only_the_part_that_changed(pc) -> None:
    screen = LiveScreen()
    first = ask(screen, pc, 0)
    pc.painted.append((100, 50, 20, 10, "#ff0000"))
    second = ask(screen, pc, first["id"])
    part = second["part"]
    assert part == {"base": first["id"], "left": 96, "top": 48, "width": 32, "height": 16}
    red, green, _ = opened(second["data"]).getpixel((110 - 96, 55 - 48))
    assert red > 200 and green < 60
    assert len(second["data"]) < len(first["data"])


def test_a_part_holds_all_changes_since_the_whole_picture(pc) -> None:
    """The phone lays one part over the whole picture, not one over the other."""
    screen = LiveScreen()
    first = ask(screen, pc, 0)
    pc.painted.append((16, 16, 16, 16, "red"))
    second = ask(screen, pc, first["id"])
    pc.painted.append((160, 160, 16, 16, "blue"))
    third = ask(screen, pc, second["id"])
    assert third["part"] == {
        "base": first["id"],
        "left": 16,
        "top": 16,
        "width": 160,
        "height": 160,
    }


def test_a_blinking_cursor_that_goes_away_again(pc) -> None:
    screen = LiveScreen()
    first = ask(screen, pc, 0)
    pc.painted.append((32, 32, 2, 16, "white"))
    second = ask(screen, pc, first["id"])
    pc.painted.clear()
    third = ask(screen, pc, second["id"])
    assert third["part"]["width"] == 16
    assert max(opened(third["data"]).getpixel((0, 4))) < 90


def test_a_big_change_is_a_whole_picture(pc) -> None:
    screen = LiveScreen()
    first = ask(screen, pc, 0)
    pc.painted.append((0, 0, 640, 300, "white"))
    assert "part" not in ask(screen, pc, first["id"])


@pytest.mark.parametrize("case", ["lost", "width"])
def test_a_phone_that_has_another_picture_gets_a_whole_one(pc, case) -> None:
    screen = LiveScreen()
    first = ask(screen, pc, 0)
    if case == "lost":
        again = ask(screen, pc, first["id"] + 1000)
    else:
        again = ask(screen, pc, first["id"], 800)
    assert again is not None and "part" not in again


def test_the_answer_comes_soon_after_the_change(pc, monkeypatch) -> None:
    monkeypatch.setattr(live, "WAIT_S", 5)

    async def go() -> float:
        screen = LiveScreen()
        first = await screen.next(pc, 1, 640, 0)
        waiting = asyncio.create_task(screen.next(pc, 1, 640, first["id"]))
        await asyncio.sleep(0.1)
        changed = time.monotonic()
        pc.painted.append((0, 0, 16, 16, "white"))
        assert await waiting is not None
        return time.monotonic() - changed

    assert asyncio.run(go()) < 1


def test_clicks_do_not_wait_for_the_picture(phone, rstate, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(live, "WAIT_S", 30)
    client, _ = phone
    with client.websocket_connect("wss://my-pc.tail1234.ts.net/v1/ws") as ws:
        ws.send_json({"type": "hello"})
        assert recv_until(ws, "hello_ok")["payload"]["live_screen"] is True
        ws.send_json(envelope("screen.capture", {"max_width": 640, "after": 0}))
        shot = recv_until(ws, "screenshot")["payload"]
        assert opened(base64.b64decode(shot["image_base64"])).size == (
            shot["width"],
            shot["height"],
        )
        waiting = envelope("screen.capture", {"max_width": 640, "after": shot["id"]})
        ws.send_json(waiting)
        ws.send_json(envelope("status.get"))
        assert recv_until(ws, "status")
        rstate.executor.ctx.adapter.painted.append((0, 0, 16, 16, "white"))
        answer = recv_until(ws, "screenshot")
        assert answer["request_id"] == waiting["request_id"]
        assert answer["payload"]["part"]["base"] == shot["id"]


def test_nothing_changed(phone) -> None:  # noqa: F811
    client, _ = phone
    first = client.post("/v1/commands", json=envelope("screen.capture", {"after": 0})).json()
    after = {"after": first["payload"]["id"]}
    second = client.post("/v1/commands", json=envelope("screen.capture", after)).json()
    assert second["payload"] == {"same": True}
