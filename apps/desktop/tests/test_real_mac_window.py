"""The JARVIS window, its water ball, microphone, voice and key store on a real Mac. Runs in
CI only: it uses the screen, the sound and the passwords of the Mac."""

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
    sys.platform != "darwin" or os.environ.get("JARVIS_REAL_DESKTOP_TESTS") != "1",
    reason="a real Mac, in CI only",
)

GROUND = (90, 60, 120)  # unlike the water, and neither black nor white


def wait_for(test: Callable[[], Any], seconds: float = 10) -> Any:
    end = time.monotonic() + seconds
    while not (found := test()) and time.monotonic() < end:
        time.sleep(0.1)
    return found


def screen(name: str) -> Any:
    """One pixel for each point, so that places in it are places on the screen."""
    import mss
    from PIL import Image

    with mss.MSS() as sct:
        place = sct.monitors[1]
        shot = sct.grab(place)
        picture = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
    if picture.width != place["width"]:
        picture = picture.resize((place["width"], place["height"]))
    if folder := os.environ.get("JARVIS_PICTURES"):
        picture.save(Path(folder) / f"{name}.png")
    return picture


def close(one: tuple[int, ...], other: tuple[int, ...]) -> bool:
    """The colours of a screen are a little different from those that were drawn."""
    return all(abs(a - b) < 25 for a, b in zip(one, other, strict=True))


@pytest.fixture
def root() -> Iterator[Any]:
    import tkinter as tk

    from jarvis_desktop import window_kit as kit

    window = tk.Tk()
    window.overrideredirect(True)
    window.configure(bg="#{:02x}{:02x}{:02x}".format(*GROUND))
    window.geometry(f"{window.winfo_screenwidth()}x600+0+0")
    window.attributes("-topmost", True)
    kit.setup(window)
    window.update()
    print("fonts", kit.font(), kit.font(medium=True), kit.mono())
    yield window
    kit._pictures.clear()
    window.destroy()


def turn(root: Any, seconds: float) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        root.update()
        time.sleep(0.01)


def front() -> int:
    from jarvis_desktop.tools import mac

    return mac.MacDesktopAdapter._front_pid()


def test_the_ball_and_the_note(root: Any) -> None:
    import Quartz

    from jarvis_desktop.island_mac import MacIsland, MacNote
    from jarvis_desktop.note import Note

    opened: list[int] = []
    below: list[Any] = []
    pressed: list[Any] = []
    root.bind("<Button-1>", lambda e: below.append((e.x_root, e.y_root)))
    ball = MacIsland(root, lambda: {"state": "ready"}, lambda: opened.append(1))
    note = MacNote(root, lambda *a: pressed.append(a))
    end_it = ("End", "end", "")
    words = Note("Listening", text="Say what JARVIS should do", buttons=(end_it,))  # type: ignore[arg-type]
    subprocess.run(["/usr/bin/open", "-a", "TextEdit"], check=True)
    try:
        for _ in range(100):  # the first picture takes long without a graphics card
            note.show(words)
            turn(root, 0.1)
            if ball._overlay._view.layer().contents() is not None:
                break
        x, y, _radius = (round(v) for v in ball.place)
        turn(root, 1)
        assert close(screen("without-ball").getpixel((x, y)), GROUND), "the AI sees the ball"

        for window in (ball._overlay._window, note._native):  # only for this picture
            window.setSharingType_(1)
        turn(root, 0.5)
        picture = screen("ball")
        assert not close(picture.getpixel((x, y)), GROUND), "no ball"
        for corner in ((ball.x + 1, ball.y + 1), (ball.x + ball.size[0] - 2, ball.y + 1)):
            assert close(picture.getpixel(corner), GROUND), "a box around the ball"

        def click(at_x: int, at_y: int) -> None:
            for kind in (
                *(Quartz.kCGEventMouseMoved, Quartz.kCGEventLeftMouseDown),
                Quartz.kCGEventLeftMouseUp,
            ):
                event = Quartz.CGEventCreateMouseEvent(None, kind, (at_x, at_y), 0)
                Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)
                turn(root, 0.08)
            turn(root, 0.4)

        editor = front()
        assert editor != os.getpid()
        click(x, y)
        assert opened, "a click on the ball does nothing"
        assert front() == editor, "a click on the ball brings JARVIS to the front"
        ball.let_through(x, y)
        click(x, y)
        assert len(opened) == 1 and below, "JARVIS clicked its own ball"

        note.show(words)
        turn(root, 0.6)
        middle = note.top.winfo_rootx() + note.top.winfo_width() // 2
        assert abs(middle - x) < 3 and note.top.winfo_rooty() > y, "not below the ball"
        subprocess.run(["/usr/bin/open", "-a", "TextEdit"], check=True)
        turn(root, 1)
        assert front() == editor
        button = note.top.winfo_children()[0].winfo_children()[0].winfo_children()[-1]
        at = (
            button.winfo_rootx() + button.winfo_width() // 2,
            button.winfo_rooty() + button.winfo_height() // 2,
        )
        note.let_through(*at)
        before = len(below)
        click(*at)
        assert not pressed and len(below) == before + 1, "JARVIS clicked its own note"
        turn(root, 0.5)
        subprocess.run(["/usr/bin/open", "-a", "TextEdit"], check=True)
        note.show(words)
        turn(root, 1)
        assert note.top.winfo_viewable()
        click(*at)
        assert pressed, "the button of the note does nothing"
        assert front() == editor, "a click on the note brings JARVIS to the front"
    finally:
        ball.close()
        note.close()


def test_the_graphics_driver_draws_the_water() -> None:
    from jarvis_desktop.island import LOOKS, SIDE
    from jarvis_desktop.island_art import Scene, draw
    from jarvis_desktop.water_gl import MacPainter

    painter = MacPainter()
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
    import Quartz

    env = {**os.environ, "JARVIS_DATA_DIR": str(tmp_path), "JARVIS_PORT": "8799"}
    env["JARVIS_RELAY_URL"] = ""
    start = [sys.executable, "-m", "jarvis_desktop.gui"]

    def windows() -> list[str]:
        there = Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly, 0)
        names = [str(w.get("kCGWindowName") or "") for w in there]
        return [n for n in names if n]

    running = subprocess.Popen(start, env=env)
    try:
        assert wait_for(lambda: "JARVIS" in windows(), 60), windows()
        time.sleep(5)
        screen("window")
        assert running.poll() is None
        assert subprocess.run(start, env=env, timeout=60).returncode == 0
        assert windows().count("JARVIS") == 1, "a second start opened a second window"
    finally:
        running.terminate()
        running.wait(15)
        for log in tmp_path.glob("logs/*.log"):
            print(log.name, log.read_text(encoding="utf-8")[-4000:])


def test_what_it_says_is_heard() -> None:
    """The Macs of GitHub have a loudspeaker of software that is also their microphone."""
    from jarvis_desktop.voice import speaker
    from jarvis_desktop.voice.hearing import level
    from jarvis_desktop.voice.mac_microphone import MacMicrophone

    assert speaker.has_voice("en") and speaker.has_voice("hi") and not speaker.has_voice("tlh")
    loud: list[float] = []
    listening, done = threading.Event(), threading.Event()
    problems: list[BaseException] = []

    def listen() -> None:
        try:
            with MacMicrophone() as microphone:
                while not done.is_set():
                    loud.append(level(microphone.read()))
                    listening.set()
        except Exception as e:
            problems.append(e)

    ear = threading.Thread(target=listen, daemon=True)
    ear.start()
    assert listening.wait(20), problems
    time.sleep(1)
    quiet, before = max(loud), time.monotonic()
    speaker.say("Hello, this is JARVIS on a Mac.\n-v\nQUIT", "en", threading.Event())
    took = time.monotonic() - before
    time.sleep(0.5)
    print("heard", quiet, max(loud), len(loud))
    assert took > 1, "it did not wait for the end"
    stop = threading.Event()
    threading.Timer(0.8, stop.set).start()
    before = time.monotonic()
    speaker.say("One two three four five six seven eight nine ten. " * 6, "en", stop)
    assert time.monotonic() - before < 2, "STOP did not end the voice"
    done.set()
    ear.join(5)
    assert max(loud) > quiet + 20, (quiet, max(loud))


def test_the_key_is_kept_in_the_keychain() -> None:
    from jarvis_desktop.main import main
    from jarvis_desktop.security.secrets import delete_api_key, get_api_key, store_api_key

    assert main(["check-keyring"]) == 0
    store_api_key("a-key-that-is-not-real-0001")
    assert get_api_key(env={}) == "a-key-that-is-not-real-0001"
    delete_api_key()
    assert get_api_key(env={}) is None
