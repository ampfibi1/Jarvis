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


def adb(*args: str, check: bool = False) -> str:
    done = subprocess.run(["adb", *args], capture_output=True, check=check)  # noqa: S603, S607
    return done.stdout.decode("utf8", "replace")


def running() -> bool:
    return bool(adb("shell", "pidof", APP).strip())


def words() -> str:
    """What is on the phone's screen, as Android's own description of it."""
    adb("shell", "uiautomator", "dump", "/sdcard/screen.xml")
    return adb("shell", "cat", "/sdcard/screen.xml")


def tap(label: str, seconds: float = 90) -> None:
    end = time.monotonic() + seconds
    spot = re.compile(
        rf'(?:text|content-desc)="{re.escape(label)}"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"'
    )
    while time.monotonic() < end:
        if found := spot.search(words()):
            left, top, right, bottom = map(int, found.groups())
            adb("shell", "input", "tap", str((left + right) // 2), str((top + bottom) // 2))
            return
        time.sleep(2)
    raise SystemExit(f"'{label}' never came on the screen")


class Look:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.wrong: list[str] = []

    def picture(self, name: str) -> None:
        done = subprocess.run(["adb", "exec-out", "screencap", "-p"], capture_output=True)  # noqa: S607
        (self.folder / f"{name}.png").write_bytes(done.stdout)

    def stays(self, name: str, seconds: int) -> None:
        for passed in range(seconds):
            time.sleep(1)
            if not running():
                self.wrong.append(f"{name}: the app closed itself after {passed + 1} s")
                break
        self.picture(name)
        print(name, "- running" if running() else "- NOT running", flush=True)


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
        pc = subprocess.Popen(  # noqa: S603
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
            adb("shell", f"am start -W -a android.intent.action.VIEW -d '{link}' {APP}")
            tap("Connect")
            look.stays("paired", 25)
            for n in range(1, OPENINGS + 1):
                adb("shell", "am", "force-stop", APP)
                time.sleep(2)
                adb("shell", "am", "start", "-W", "-n", f"{APP}/.MainActivity")
                look.stays(f"opened-{n}", 20)
        finally:
            (folder / "phone.log").write_text(adb("logcat", "-d"), encoding="utf8")
            (folder / "crash.log").write_text(adb("logcat", "-b", "crash", "-d"), encoding="utf8")
            pc.terminate()
    for line in look.wrong:
        print("WRONG", line)
    return 1 if look.wrong else 0


if __name__ == "__main__":
    raise SystemExit(main())
