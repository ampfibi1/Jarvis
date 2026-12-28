"""The commands that need no AI, as one list: for the listener on this PC and for the phone.

Both use it to know that a sentence is complete, so that they need not wait for more.
"""

from __future__ import annotations

import re
from collections.abc import Collection
from typing import Any

from jarvis_desktop.orchestration.instant import AFTER, BEFORE, phrases

# What the English listener may hear before a name.
_OPENING = ("open", "launch", "start", "go to")
_FIXED = (
    *("scroll up", "scroll down", "page up", "page down"),
    *("next tab", "previous tab", "new tab", "open browser", "open calculator"),
)
# Sounds like a command, but is none. The listener knows them, so that it need not take the
# nearest command instead.
DECOYS = (
    *("open the mail", "open face", "open the face", "open new tube", "open a new tube"),
    *("open the book", "open my book"),
)
MAX_WORDS = 4
MIN_LETTERS = 3
_DIGITS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]


def spoken(names: Collection[str]) -> dict[str, str]:
    """What the English listener may hear -> the command to run."""
    book = {phrase: phrase for phrase in _FIXED}
    for name in names:
        heard = re.sub(r"\b\d\b", lambda m: _DIGITS[int(m[0])], name)
        if (
            re.fullmatch(r"[a-z' ]+", heard)
            and len(heard.replace(" ", "")) >= MIN_LETTERS
            and len(heard.split()) <= MAX_WORDS
        ):
            book.update({f"{word} {heard}": f"{word} {name}" for word in _OPENING})
    return {heard: command for heard, command in book.items() if heard not in DECOYS}


def for_phone(names: Collection[str]) -> dict[str, Any]:
    return {
        "names": sorted(names),
        "before": list(BEFORE),
        "after": list(AFTER),
        "phrases": sorted({*_FIXED, *phrases()}),
    }
