"""Reads answers aloud with the voices of macOS."""

from __future__ import annotations

import logging
import re
import subprocess
import threading
from functools import cache

log = logging.getLogger(__name__)

_SAY = "/usr/bin/say"
_LINE = re.compile(r"^(?P<name>.+?)\s+(?P<tag>[a-z]{2,3}(?:[_-]\w+)+)\s+#")
# Made for fun: they sing, whisper or ring like bells.
_FUN = frozenset(
    (
        *("Albert", "Bad News", "Bahh", "Bells", "Boing", "Bubbles", "Cellos", "Good News"),
        *("Jester", "Organ", "Superstar", "Trinoids", "Whisper", "Wobble", "Zarvox"),
        *("Fred", "Junior", "Kathy", "Ralph"),
    )
)


def voices(listing: str) -> list[tuple[str, str]]:
    """(name, language) of what ``say -v ?`` writes."""
    found = []
    for line in listing.splitlines():
        if (m := _LINE.match(line)) and m["name"].strip() not in _FUN:
            found.append((m["name"].strip(), m["tag"].replace("_", "-")))
    return found


def best(tag: str, known: list[tuple[str, str]]) -> str | None:
    """The same country first, then the same language. The better voices of a language have
    a word in brackets: "Ava (Premium)"."""

    def rank(voice: tuple[str, str]) -> tuple[bool, bool, bool]:
        name, of = voice
        return of.lower() != tag.lower(), "(Premium)" not in name, "(Enhanced)" not in name

    language = tag.lower().partition("-")[0]
    fits = [v for v in known if v[1].lower().partition("-")[0] == language]
    return min(fits, key=rank)[0] if fits else None


@cache
def _installed() -> tuple[tuple[str, str], ...]:
    done = subprocess.run([_SAY, "-v", "?"], capture_output=True, timeout=20, check=True)
    return tuple(voices(done.stdout.decode("utf-8", "replace")))


def _voice(tag: str) -> str | None:
    try:
        return best(tag, list(_installed()))
    except (OSError, subprocess.SubprocessError):
        log.warning("could not ask macOS for its voices", exc_info=True)
        return None


def has_voice(tag: str) -> bool:
    return _voice(tag) is not None


def say(text: str, tag: str, ended: threading.Event) -> None:
    """Returns when it is said, or as soon as ``ended`` is set."""
    voice = _voice(tag)
    if voice is None:
        log.info("no voice for this language", extra={"fields": {"language": tag}})
        return
    plain = text.replace("[[", " ").replace("]]", " ")  # orders to the voice, not words
    try:
        speaks = subprocess.Popen(
            [_SAY, "-v", voice, "-f", "-"],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        log.warning("could not read the answer aloud", exc_info=True)
        return
    try:
        if speaks.stdin is not None:
            speaks.stdin.write(plain.encode())
            speaks.stdin.close()
        while speaks.poll() is None:
            if ended.wait(0.05):
                return
    except OSError:  # no loudspeaker, for example: the words are on the screen
        log.warning("could not read the answer aloud", exc_info=True)
    finally:
        if speaks.poll() is None:
            speaks.terminate()
        speaks.wait()
