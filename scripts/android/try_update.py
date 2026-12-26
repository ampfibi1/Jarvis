"""Prove that the installed Android app updates itself, and only with what our key signed.

For an emulator (see build.yml). The app must be built with a test key and with the address
of `npm run dev` in relay/, which serves relay/site. The folder <update> is what
relay/app.mjs made from a changed app: the first page has other words.

    python scripts/android/try_update.py <app>.apk <update> <old words> <new words> <pictures>
"""

from __future__ import annotations

import json
import shutil
import sys
import time
from pathlib import Path

from try_paired import APP, adb, running, say, tap, words

SERVED = Path(__file__).parents[2] / "relay" / "site" / "app"


def opened(expected: str, name: str, folder: Path) -> bool:
    """Start the app afresh and wait for these words."""
    say("am", "force-stop", APP)
    say("am", "start", "-W", "-n", f"{APP}/.MainActivity")
    end = time.monotonic() + 90
    seen = False
    while not seen and time.monotonic() < end:
        time.sleep(2)
        seen = f'"{expected}"' in words()
        if not seen:
            tap("Wait", "Close app")  # a new emulator asks about its own programs
    (folder / f"{name}.png").write_bytes(adb("exec-out", "screencap", "-p"))
    print(name, "-", "shows" if seen else "DOES NOT SHOW", repr(expected), flush=True)
    return seen and running()


def serve(update: Path, *, forged: bool) -> None:
    """Put the update online; a forged one has a changed manifest under the real signature."""
    shutil.rmtree(SERVED, ignore_errors=True)
    shutil.copytree(update, SERVED)
    if forged:
        for file in SERVED.glob("android/*/manifest.json"):
            manifest = json.loads(file.read_text("utf8"))
            manifest["metadata"] = {"by": "somebody else"}
            file.write_text(json.dumps(manifest, separators=(",", ":")), "utf8")
    time.sleep(10)  # the server looks at its folder now and then


def main() -> int:
    apk, update, old, new = sys.argv[1], Path(sys.argv[2]), sys.argv[3], sys.argv[4]
    folder = Path(sys.argv[5])
    folder.mkdir(parents=True, exist_ok=True)
    say("until pm path android; do sleep 1; done; sleep 20")
    print(adb("install", "--no-streaming", apk, seconds=200).decode("utf8", "replace"), flush=True)
    right = True
    try:
        right &= opened(old, "1-as-installed", folder)
        serve(update, forged=True)
        right &= opened(old, "2-forged-update-is-there", folder)
        time.sleep(30)
        right &= opened(old, "3-forged-update-was-refused", folder)
        serve(update, forged=False)
        right &= opened(old, "4-real-update-is-there", folder)
        time.sleep(30)
        right &= opened(new, "5-updated", folder)
        say("svc wifi disable; svc data disable")
        right &= opened(new, "6-updated-and-offline", folder)
    finally:
        (folder / "phone.log").write_bytes(adb("logcat", "-d"))
    return 0 if right else 1


if __name__ == "__main__":
    raise SystemExit(main())
