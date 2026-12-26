"""The JARVIS window, its water ball, microphone, voice and key store on a real Linux
desktop. Runs in CI only: it uses the screen, the sound and the passwords of the PC."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.skipif(
    sys.platform != "linux" or os.environ.get("JARVIS_REAL_DESKTOP_TESTS") != "1",
    reason="a real Linux desktop, in CI only",
)

GROUND = (90, 60, 120)  # unlike the water, and neither black nor white


def wait_for(test: Callable[[], Any], seconds: float = 10) -> Any:
    end = time.monotonic() + seconds
    while not (found := test()) and time.monotonic() < end:
        time.sleep(0.1)
    return found


def screen(name: str) -> Any:
    import mss
    from PIL import Image

    with mss.MSS() as sct:
        shot = sct.grab(sct.monitors[0])
        picture = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
    if folder := os.environ.get("JARVIS_PICTURES"):
        picture.save(Path(folder) / f"{name}.png")
    return picture


@pytest.fixture
def root() -> Iterator[Any]:
    import tkinter as tk

    from jarvis_desktop import window_kit as kit

    window = tk.Tk()
    window.overrideredirect(True)
    window.configure(bg="#{:02x}{:02x}{:02x}".format(*GROUND))
    window.geometry(f"{window.winfo_screenwidth()}x500+0+0")
    kit.setup(window)
    window.update()
    families = {kit.font()[0], kit.font(medium=True)[0], kit.mono()[0]}
    assert families == {"Geist", "Geist Medium", "Geist Mono"}
    yield window
    kit._pictures.clear()
    window.destroy()


def turn(root: Any, seconds: float) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        root.update()
        time.sleep(0.01)


@pytest.mark.parametrize("blends", [False, True])
def test_the_ball_and_the_note(root: Any, blends: bool) -> None:
    from Xlib import X, display
    from Xlib.ext import xtest

    from jarvis_desktop.island_x11 import X11Island, X11Note
    from jarvis_desktop.note import Note

    compositor = subprocess.Popen(["/usr/bin/picom", "--backend", "xrender"]) if blends else None
    time.sleep(1.5 if blends else 0)
    opened: list[int] = []
    below: list[Any] = []
    root.bind("<Button-1>", lambda e: below.append((e.x_root, e.y_root)))
    ball = X11Island(root, lambda: {"state": "ready"}, lambda: opened.append(1))
    note = X11Note(root, lambda *_a: None)
    words = Note("Listening", text="Say what JARVIS should do", small=("For example",))
    try:
        x, y, _radius = (round(v) for v in ball.place)
        y += ball.y
        seen, end = GROUND, time.monotonic() + 15  # the first picture takes long without a card
        while seen == GROUND and time.monotonic() < end:
            note.show(words)
            turn(root, 0.1)
            seen = screen("ball").getpixel((x, y))
            assert seen != (0, 0, 0), "a black square before the ball"
        turn(root, 1)
        assert ball.works
        picture = screen(f"ball{'-blended' if blends else ''}")
        assert picture.getpixel((x, y)) != GROUND, "no ball"
        for corner in ((ball.x + 1, ball.y + 1), (ball.x + ball.size[0] - 2, ball.y + 1)):
            assert picture.getpixel(corner) == GROUND, "a box around the ball"

        mouse = display.Display()

        def click(at_x: int, at_y: int) -> None:
            for kind, detail, px, py in (
                (X.MotionNotify, 0, at_x, at_y),
                (X.ButtonPress, 1, 0, 0),
                (X.ButtonRelease, 1, 0, 0),
            ):
                xtest.fake_input(mouse, kind, detail, x=px, y=py)
                mouse.sync()
                turn(root, 0.05)
            turn(root, 0.3)

        click(ball.x + 2, ball.y + 2)
        assert below and not opened, "the clear space around the ball takes clicks"
        click(x, y)
        assert opened and len(below) == 1
        ball.let_through(x, y)
        click(x, y)
        assert len(opened) == 1 and len(below) == 2, "JARVIS clicked its own ball"

        note.show(words)
        turn(root, 0.6)
        middle = note.top.winfo_rootx() + note.top.winfo_width() // 2
        assert abs(middle - x) < 3 and note.top.winfo_rooty() > y, "not below the ball"
        inside = note.top.winfo_rootx() + 20, note.top.winfo_rooty() + 20
        note.let_through(*inside)
        click(*inside)
        assert len(below) == 3, "JARVIS clicked its own note"
        turn(root, 0.5)
        note.show(words)
        turn(root, 0.3)
        assert note.top.winfo_viewable()
        assert screen("note").getpixel(inside) != GROUND
    finally:
        ball.close()
        note.close()
        if compositor:
            compositor.terminate()
            compositor.wait()


def test_the_graphics_driver_draws_the_water() -> None:
    from jarvis_desktop.island import LOOKS, SIDE
    from jarvis_desktop.island_art import Scene, draw
    from jarvis_desktop.water_gl import LinuxPainter

    painter = LinuxPainter()
    scene = Scene(2.0, (SIDE / 2, SIDE / 2), SIDE * 0.42, LOOKS["listening"], 3, 5, 0.4, 0.0)
    try:
        picture = draw(painter, scene)
    finally:
        painter.close()
    if folder := os.environ.get("JARVIS_PICTURES"):
        picture.convert("RGBA").save(Path(folder) / "water.png")
    middle = picture.getpixel((picture.width // 2, picture.height // 2))
    assert middle[3] > 100 and max(middle[:3]) > 40
    assert picture.getpixel((0, 0))[3] == 0


def test_the_program(tmp_path: Path) -> None:
    """Started like a person does it: the window with the code, then a second start."""
    env = {**os.environ, "JARVIS_DATA_DIR": str(tmp_path), "JARVIS_PORT": "8799"}
    env["JARVIS_RELAY_URL"] = ""
    start = [sys.executable, "-m", "jarvis_desktop.gui"]
    from Xlib import X, display

    x = display.Display()
    top = x.screen().root

    def windows() -> list[str]:
        found = top.get_full_property(x.get_atom("_NET_CLIENT_LIST"), X.AnyPropertyType)
        names = []
        for one in found.value if found else []:
            name = x.create_resource_object("window", one).get_full_property(
                x.get_atom("_NET_WM_NAME"), X.AnyPropertyType
            )
            names.append(name.value.decode() if name else "")
        return names

    running = subprocess.Popen(start, env=env)
    try:
        assert wait_for(lambda: "JARVIS" in windows(), 40), windows()
        time.sleep(4)
        screen("window")
        assert running.poll() is None
        assert subprocess.run(start, env=env, timeout=40).returncode == 0
        assert windows().count("JARVIS") == 1, "a second start opened a second window"
    finally:
        running.terminate()
        running.wait(15)
        for log in tmp_path.glob("logs/*.log"):
            print(log.name, log.read_text(encoding="utf-8")[-4000:])


def test_what_it_says_is_heard() -> None:
    """The voice speaks into a loudspeaker of software, and the microphone listens there."""
    from jarvis_desktop.voice import speaker
    from jarvis_desktop.voice.hearing import level
    from jarvis_desktop.voice.pulse import PulseMicrophone

    assert speaker.has_voice("en") and speaker.has_voice("hi") and not speaker.has_voice("tlh")
    loud: list[float] = []
    listening, done = threading.Event(), threading.Event()

    def listen() -> None:
        with PulseMicrophone() as microphone:
            while not done.is_set():
                loud.append(level(microphone.read()))
                listening.set()

    ear = threading.Thread(target=listen, daemon=True)
    ear.start()
    assert listening.wait(5)
    time.sleep(1)
    quiet, before = max(loud), time.monotonic()
    speaker.say("Hello, this is JARVIS on Linux.\n.\nQUIT", "en", threading.Event())
    took = time.monotonic() - before
    time.sleep(0.5)
    assert took > 1, "it did not wait for the end"
    assert max(loud) > quiet + 20, (quiet, max(loud))

    stop = threading.Event()
    threading.Timer(0.8, stop.set).start()
    before = time.monotonic()
    speaker.say("One two three four five six seven eight nine ten. " * 6, "en", stop)
    assert time.monotonic() - before < 2, "STOP did not end the voice"
    done.set()
    ear.join(5)


def test_the_key_is_kept_in_the_password_store() -> None:
    from jarvis_desktop.main import main
    from jarvis_desktop.security.secrets import delete_api_key, get_api_key, store_api_key

    assert main(["check-keyring"]) == 0
    store_api_key("a-key-that-is-not-real-0001")
    assert get_api_key(env={}) == "a-key-that-is-not-real-0001"
    delete_api_key()
    assert get_api_key(env={}) is None
