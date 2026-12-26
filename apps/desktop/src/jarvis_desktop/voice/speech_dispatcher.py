"""Reads answers aloud on Linux with speech-dispatcher, the voices of the desktop.

It is asked through its own connection and not with a command: what a command is given can
be seen by every other user of the PC.
"""

from __future__ import annotations

import contextlib
import logging
import os
import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path

from jarvis_desktop.tools.linux_apps import clean_env

log = logging.getLogger(__name__)

_LAST_S = 300  # no answer is longer than this
_ENDED = (702, 703)  # said, or stopped
_DUMMY = "dummy"  # its "voice" that says in English that nothing works


def _address() -> Path:
    folder = os.environ.get("XDG_RUNTIME_DIR") or str(Path.home() / ".cache")
    return Path(folder) / "speech-dispatcher" / "speechd.sock"


def best(wanted: str, languages: list[str]) -> str | None:
    """The same country first, then the same language."""
    wanted = wanted.lower()
    there = {one.lower().replace("_", "-"): one for one in languages}
    if wanted in there:
        return there[wanted]
    near = [one for code, one in there.items() if code.split("-")[0] == wanted.split("-")[0]]
    return min(near, key=len) if near else None


def languages_of(lines: list[str]) -> list[str]:
    """From the list of voices: name, language and kind with tabs between them."""
    found = [line.split("\t") for line in lines]
    return [f[1] for f in found if len(f) >= 2 and f[1] and f[1] != "none"]


def harmless(text: str) -> str:
    """A line with one dot only would end the text and begin a command."""
    lines = text.replace("\r", "\n").split("\n")
    return "\r\n".join(f".{line}" if line.startswith(".") else line for line in lines if line)


class Speech:
    def __init__(self, timeout_s: float = 5.0) -> None:
        self._line = b""
        self._socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)  # type: ignore[attr-defined,unused-ignore]
        self._socket.settimeout(timeout_s)
        try:
            self._connect()
            self.ask("SET SELF CLIENT_NAME user:jarvis:main")
        except BaseException:
            self._socket.close()
            raise

    def _connect(self) -> None:
        try:
            self._socket.connect(str(_address()))
            return
        except OSError:
            program = shutil.which("speech-dispatcher")
            if program is None:
                raise
        subprocess.run(  # noqa: S603 - it leaves a copy of itself behind and ends
            [program, "--spawn", "--communication-method", "unix_socket"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=10,
            check=False,
            env=clean_env(),
        )
        for wait in (0.1, 0.3, 0.6, 1.0, 2.0):
            with contextlib.suppress(OSError):
                self._socket.connect(str(_address()))
                return
            time.sleep(wait)
        self._socket.connect(str(_address()))

    def _read_line(self) -> str:
        while b"\r\n" not in self._line:
            more = self._socket.recv(65536)
            if not more:
                raise OSError("speech-dispatcher ended")
            self._line += more
        line, _, self._line = self._line.partition(b"\r\n")
        return line.decode("utf-8", "replace")

    def answer(self) -> tuple[int, list[str]]:
        """A number and what goes with it: "249-English<tab>en", ..., "249 OK"."""
        told: list[str] = []
        while True:
            line = self._read_line()
            code = int(line[:3])
            if line[3:4] != "-":
                return code, told
            told.append(line[4:])

    def ask(self, command: str) -> list[str]:
        self._socket.sendall(command.encode() + b"\r\n")
        while True:
            code, told = self.answer()
            if code < 700:  # else news about what is being said
                break
        if code >= 300:
            raise OSError(f"speech-dispatcher: {code}")
        return told

    def languages(self) -> list[str]:
        if all(_DUMMY in m for m in self.ask("LIST OUTPUT_MODULES")):
            return []
        return languages_of(self.ask("LIST SYNTHESIS_VOICES"))

    def say(self, text: str, ended: threading.Event) -> None:
        for kind in ("END", "CANCEL"):
            self.ask(f"SET SELF NOTIFICATION {kind} ON")
        self._socket.sendall(b"SPEAK\r\n")
        if self.answer()[0] != 230:
            raise OSError("speech-dispatcher takes no text")
        self._socket.sendall(harmless(text).encode() + b"\r\n.\r\n")
        if self.answer()[0] != 225:
            raise OSError("speech-dispatcher did not take the text")
        self._socket.settimeout(0.05)
        last = time.monotonic() + _LAST_S
        while time.monotonic() < last:
            with contextlib.suppress(TimeoutError):
                if self.answer()[0] in _ENDED:
                    return
            if ended.is_set():
                break
        self._socket.sendall(b"CANCEL SELF\r\n")

    def close(self) -> None:
        with contextlib.suppress(OSError):
            self._socket.sendall(b"QUIT\r\n")
        self._socket.close()


def has_voice(tag: str) -> bool:
    try:
        speech = Speech()
    except (OSError, ValueError, subprocess.SubprocessError):
        return False
    try:
        return best(tag, speech.languages()) is not None
    except (OSError, ValueError):
        log.warning("could not ask for the voices", exc_info=True)
        return False
    finally:
        speech.close()


def say(text: str, tag: str, ended: threading.Event) -> None:
    speech = None
    try:
        speech = Speech()
        voice = best(tag, speech.languages())
        if voice is None:
            log.info("no voice for this language", extra={"fields": {"language": tag}})
            return
        speech.ask(f"SET SELF LANGUAGE {voice}")
        speech.say(text, ended)
    except (OSError, ValueError, subprocess.SubprocessError):
        # No loudspeaker or no voices, for example: the words are on the screen.
        log.warning("could not read the answer aloud", exc_info=True)
    finally:
        if speech is not None:
            speech.close()
