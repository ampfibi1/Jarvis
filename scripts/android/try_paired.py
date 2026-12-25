"""Pair the installed Android app with a practice PC, then close and open it again.

First as in one home network, then as between two networks: only through the relay.

For an emulator that has the app already (see build.yml); the PC's desktop is an invented
one, a clock (see `practice_pc`). Fails when the app is not running at any of these moments.

    python scripts/android/try_paired.py <folder for pictures and logs>
"""

from __future__ import annotations

import itertools
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

APP = "com.jarvis.mobile"
PORT = 8797  # the encrypted connection listens on the next one
PC = f"10.0.2.2:{PORT + 1}"  # the emulator's name for this computer
OPENINGS = 3
BOUNDS = r'bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"'


def adb(*args: str, seconds: float = 60) -> bytes:
    try:
        done = subprocess.run(["adb", *args], capture_output=True, timeout=seconds)  # noqa: S603, S607
    except subprocess.TimeoutExpired:
        print("no answer to", *args[:4], flush=True)
        return b""
    return done.stdout


def say(*args: str) -> str:
    return adb("shell", *args).decode("utf8", "replace")


def running() -> bool:
    return bool(say("pidof", APP).strip())


def words() -> str:
    """What is on the phone's screen, as Android's own description of it."""
    say("rm", "-f", "/sdcard/screen.xml")
    adb("shell", "uiautomator", "dump", "/sdcard/screen.xml", seconds=20)
    return say("cat", "/sdcard/screen.xml")


def tap(*labels: str) -> str:
    """Tap the first of these that is on the screen; '' when none is."""
    screen = words()
    for label in labels:
        named = rf'(?:text|content-desc)="{re.escape(label)}"[^>]*'
        if found := re.search(named + BOUNDS, screen):
            left, top, right, bottom = map(int, found.groups())
            say("input", "tap", str((left + right) // 2), str((top + bottom) // 2))
            return label
    return ""


def connect(link: str) -> bool:
    """Open the link of the QR code and say yes."""
    end = time.monotonic() + 150
    sent = float("-inf")
    while time.monotonic() < end:
        if time.monotonic() - sent > 40:
            say(f"am start -a android.intent.action.VIEW -d '{link}' {APP}")
            sent = time.monotonic()
        # A new emulator is slow and Android may ask about its own programs.
        if tap("Connect", "Wait", "Close app") == "Connect":
            return True
        time.sleep(2)
    return False


class Look:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.wrong: list[str] = []

    def picture(self, name: str) -> None:
        (self.folder / f"{name}.png").write_bytes(adb("exec-out", "screencap", "-p"))

    def stays(self, name: str, seconds: int) -> None:
        for passed in range(seconds):
            time.sleep(1)
            if not running():
                self.wrong.append(f"{name}: the app closed itself after {passed + 1} s")
                break
        self.picture(name)
        print(name, "- running" if running() else "- NOT running", flush=True)

    def verdict(self) -> int:
        for line in self.wrong:
            print("WRONG", line, flush=True)
        return 1 if self.wrong else 0


def practice_pc() -> int:
    """JARVIS with a desktop that shows a running clock, and a log of the pictures it sent."""
    from PIL import Image, ImageDraw, ImageFont

    from jarvis_desktop import main as program
    from jarvis_desktop.tools.desktop import Picture
    from jarvis_desktop.tools.fake import FakeDesktopAdapter
    from jarvis_desktop.tools.live import LiveScreen

    began = time.monotonic()
    font = ImageFont.load_default(120)

    def picture(self: FakeDesktopAdapter, monitor: int, max_width: int, unless: bytes) -> Picture:
        image = Image.new("RGB", (1280, 720), "#27343f")
        draw = ImageDraw.Draw(image)
        for n in range(8):
            draw.rectangle((60 + n * 150, 560, 170 + n * 150, 670), fill=f"hsl({n * 45},50%,50%)")
        draw.text((320, 260), f"{time.monotonic() - began:07.1f}", font=font, fill="white")
        return Picture(image, 0, 0, monitor, 1.0)

    answer = LiveScreen._answer

    def counted(self: LiveScreen, *args: Any) -> dict[str, Any] | None:
        got = answer(self, *args)
        if got is not None:
            kind = "part" if "part" in got else "whole"
            print(f"PICTURE {time.monotonic():.2f} {kind} {len(got['data'])}", flush=True)
        return got

    FakeDesktopAdapter.picture = picture  # type: ignore[method-assign]
    LiveScreen._answer = counted  # type: ignore[method-assign]
    sys.argv = ["jarvis-desktop", "serve", "--fake"]
    return program.main()


def told(log: Path) -> str:
    """How quickly the pictures came, and how big they were."""
    lines = [x.split() for x in log.read_text("utf8", "replace").splitlines() if "PICTURE" in x]
    if len(lines) < 2:
        return f"{len(lines)} pictures"
    seconds = sum(min(2.0, float(b[1]) - float(a[1])) for a, b in itertools.pairwise(lines))
    parts = [int(x[3]) for x in lines if x[2] == "part"]
    wholes = [int(x[3]) for x in lines if x[2] == "whole"]
    return (
        f"{len(lines) / max(seconds, 0.1):.1f} pictures a second; "
        f"{len(wholes)} whole ones of {sum(wholes) // max(len(wholes), 1)} bytes, "
        f"{len(parts)} parts of {sum(parts) // max(len(parts), 1)} bytes"
    )


def one_pc(look: Look, way: str, relay: str) -> None:
    folder = look.folder
    env = {
        **os.environ,
        "JARVIS_DATA_DIR": tempfile.mkdtemp(),
        "JARVIS_PORT": str(PORT),
        "JARVIS_RELAY_URL": relay,
        "JARVIS_DIRECT": "false" if relay else "true",
    }
    from jarvis_desktop.client import AgentClient
    from jarvis_desktop.config import Settings
    from jarvis_desktop.link.identity import b64, load_identity

    log_file = folder / f"{way}-pc.log"
    say("pm", "clear", APP)  # a phone that knows no PC yet
    with log_file.open("wb") as log:
        pc = subprocess.Popen(  # noqa: S603
            [sys.executable, __file__, "--pc"], env=env, stdout=log, stderr=subprocess.STDOUT
        )
        try:
            time.sleep(10)
            settings = Settings.from_env(env)
            code = AgentClient(settings).request("POST", "/v1/pairing/start")[1]["code"]
            who = load_identity(settings.data_dir)
            link = f"jarvis://pair?k={b64(who.public)}&c={code}"
            link += f"&i={who.room}&r={relay}" if relay else f"&d={PC}"
            if not connect(link):
                look.wrong.append(f"{way}: 'Connect' never came on the screen")
                look.picture(f"{way}-no-connect")
                (folder / f"{way}-no-connect.xml").write_text(words(), encoding="utf8")
                return
            look.stays(f"{way}-paired", 25)
            for n in range(1, OPENINGS + 1):
                say("am", "force-stop", APP)
                time.sleep(2)
                say("am", "start", "-n", f"{APP}/.MainActivity")
                look.stays(f"{way}-opened-{n}", 15)
            say("am", "force-stop", APP)
        finally:
            pc.terminate()
            pc.wait(20)
    seen = told(log_file)
    print(f"{way}: {seen}", flush=True)
    if "whole" not in seen:
        look.wrong.append(f"{way}: the picture of the PC never came")


def main() -> int:
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    from jarvis_desktop.config import DEFAULT_RELAY

    look = Look(folder)
    adb("logcat", "-c")
    try:
        one_pc(look, "home", "")
        one_pc(look, "away", DEFAULT_RELAY)
    finally:
        (folder / "phone.log").write_bytes(adb("logcat", "-d"))
        crash = adb("logcat", "-b", "crash", "-d")
        (folder / "crash.log").write_bytes(crash)
        print(crash.decode("utf8", "replace")[:3000])
    return look.verdict()


if __name__ == "__main__":
    raise SystemExit(practice_pc() if sys.argv[1:] == ["--pc"] else main())
