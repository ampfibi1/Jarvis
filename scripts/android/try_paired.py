"""Pair the installed Android app with a practice PC, then close and open it again.

For an emulator that has the app already (see build.yml); the PC's desktop is an invented
one (`serve --fake`). Fails when the app is not running at any of these moments.

    python scripts/android/try_paired.py <folder for pictures and logs>
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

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


def main() -> int:
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    env = {
        **os.environ,
        "JARVIS_DATA_DIR": tempfile.mkdtemp(),
        "JARVIS_PORT": str(PORT),
        "JARVIS_RELAY_URL": "",
        "JARVIS_DIRECT": "true",
    }
    os.environ.update(env)
    from jarvis_desktop.client import AgentClient
    from jarvis_desktop.config import Settings
    from jarvis_desktop.link.identity import b64, load_identity

    look = Look(folder)
    with (folder / "pc.log").open("wb") as log:
        pc = subprocess.Popen(
            [sys.executable, "-m", "jarvis_desktop.main", "serve", "--fake"],
            env=env,
            stdout=log,
            stderr=log,
        )
        try:
            time.sleep(8)
            settings = Settings.from_env()
            code = AgentClient(settings).request("POST", "/v1/pairing/start")[1]["code"]
            key = b64(load_identity(settings.data_dir).public)
            adb("logcat", "-c")
            link = f"jarvis://pair?k={key}&c={code}&d={PC}"
            if not connect(link):
                look.wrong.append("'Connect' never came on the screen")
                look.picture("no-connect")
                (folder / "no-connect.xml").write_text(words(), encoding="utf8")
                return look.verdict()
            look.stays("paired", 25)
            for n in range(1, OPENINGS + 1):
                say("am", "force-stop", APP)
                time.sleep(2)
                say("am", "start", "-n", f"{APP}/.MainActivity")
                look.stays(f"opened-{n}", 20)
        finally:
            (folder / "phone.log").write_bytes(adb("logcat", "-d"))
            (folder / "crash.log").write_bytes(crash := adb("logcat", "-b", "crash", "-d"))
            pc.terminate()
            print(crash.decode("utf8", "replace")[:3000])
    return look.verdict()


if __name__ == "__main__":
    raise SystemExit(main())
