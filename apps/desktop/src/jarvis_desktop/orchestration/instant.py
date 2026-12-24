"""Instant commands: short, fixed phrases that need no AI at all.

"Scroll down", "open calculator" or "next tab" run at once, without a model call
and even without an AI key. Only a whole request that matches exactly counts:
"open Chrome and search the weather" is a task for the model. A match is an
ordinary tool call and goes through the same policy, approvals and stop button.

The idea and the English shortcuts are adapted from Freefall, the phrases in 67
languages (phrases.json) come from Opensky. Both are MIT licensed; see
THIRD_PARTY_NOTICES.md.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Collection
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any

SCROLL_NOTCHES = 5
MAX_NOTCHES = 20

BROWSER_PROCESSES = frozenset(
    {
        "chrome.exe",
        "msedge.exe",
        "firefox.exe",
        "brave.exe",
        "opera.exe",
        "vivaldi.exe",
        "chromium.exe",
        "zen.exe",
        "arc.exe",
        "librewolf.exe",
        "waterfox.exe",
    }
)


@dataclass(frozen=True)
class Instant:
    tool: str
    description: str
    args: dict[str, Any] = field(default_factory=dict)
    language: str = "en"
    # The keys mean something else in other programs, so a browser must be in front.
    browser_only: bool = False


@cache
def _phrases() -> dict[str, dict[str, Any]]:
    path = Path(__file__).with_name("phrases.json")
    data: dict[str, dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))
    return data


def normalize(text: str) -> str:
    """Lower case, single spaces, no closing punctuation or Arabic vowel marks."""
    text = unicodedata.normalize("NFC", text).lower().replace("’", "'")
    text = re.sub("[\u064b-\u0652\u0640]", "", text)
    return re.sub(r"[\s。.!！?？؟۔।።]+$", "", " ".join(text.split()))


@cache
def _phrasebook() -> dict[str, tuple[str, str]]:
    """Phrase -> (command, language)."""
    book: dict[str, tuple[str, str]] = {}
    for language, row in _phrases().items():
        for command in ("up", "down", "calculator", "browser"):
            said = row[command]
            for phrase in said if isinstance(said, list) else [said]:
                book.setdefault(normalize(phrase), (command, language))
    return book


def done_word(language: str) -> str:
    """ "Done" in this language, or in English."""
    book = _phrases()
    row = book.get(language) or book.get(language.split("-")[0]) or book["en"]
    return str(row["done"])


_POLITE = re.compile(r"^(?:(?:please|hey jarvis|jarvis|can you|could you)[,\s]+)+")
_SCROLL = re.compile(
    r"scroll (up|down)(?: (?:by )?(\d{1,2})(?: (?:times|notches|steps|lines))?"
    r"| (a (?:little )?bit|a little|a lot|more))?"
)
_PAGE = re.compile(r"page (up|down)|(?:scroll|go) (up|down) (?:a|one) (?:page|screen)")
_TAB = re.compile(r"(?:(?:go|switch) to )?(?:the )?(next|previous|prev) tab")
_NEW_TAB = re.compile(r"(?:open )?(?:a )?new tab|(?:abr[ea] )?(?:una )?nueva pestaña")
_FIND = re.compile(
    r"find (?:on|in) (?:this |the )?page|search (?:on )?(?:this|the) page"
    r"|buscar en (?:la|esta) página"
)
_UNDO = re.compile(r"undo(?: (?:that|it|this))?|deshac(?:er|e)(?: eso)?")
_OPEN = re.compile(r"(?:open|launch|start) (?:the )?(.{2,40}?)(?: app)?")


def match(text: str, apps: Collection[str], browsers: Collection[str] = ()) -> Instant | None:
    """The instant command this whole request is, or None (a task for the model).

    ``apps`` are the app ids that can be opened, ``browsers`` those that are browsers.
    """
    said = normalize(text)
    hit = _phrasebook().get(said)
    if hit is not None:
        command, language = hit
        if command in ("up", "down"):
            return _scroll(command, SCROLL_NOTCHES, language)
        if command == "calculator":
            return _open("calculator", language) if "calculator" in apps else None
        # Which browser is a real question if there are several; the model may ask.
        browser = next((b for b in browsers if b in apps), None)
        return _open(browser, language) if browser else None

    said = re.sub(r" please$", "", _POLITE.sub("", said))
    if m := _SCROLL.fullmatch(said):
        amount = {None: SCROLL_NOTCHES, "a lot": 12, "more": SCROLL_NOTCHES}.get(m[3], 2)
        return _scroll(m[1], min(int(m[2]), MAX_NOTCHES) if m[2] else amount)
    if m := _PAGE.fullmatch(said):
        key = "pageup" if "up" in (m[1], m[2]) else "pagedown"
        return Instant("keyboard_press", f"Page {key[4:]}", {"key": key})
    if m := _TAB.fullmatch(said):
        keys = ["ctrl", "tab"] if m[1] == "next" else ["ctrl", "shift", "tab"]
        return Instant(
            "keyboard_hotkey", f"Switch to the {m[1]} tab", {"keys": keys}, browser_only=True
        )
    if _NEW_TAB.fullmatch(said):
        return _keys("t", "Open a new tab", said)
    if _FIND.fullmatch(said):
        return _keys("f", "Open the find bar", said)
    if _UNDO.fullmatch(said):
        return Instant(
            "keyboard_hotkey",
            "Undo",
            {"keys": ["ctrl", "z"]},
            "es" if said.startswith("deshac") else "en",
        )
    if m := _OPEN.fullmatch(said):
        app = re.sub(r"[^a-z0-9]+", "-", m[1]).strip("-")
        if app in apps:  # an exact name only: "open my report" is for the model
            return _open(app)
    return None


def _scroll(direction: str, notches: int, language: str = "en") -> Instant:
    amount = max(1, notches) * (1 if direction == "up" else -1)
    return Instant("mouse_scroll", f"Scroll {direction}", {"notches": amount}, language)


def _open(app: str, language: str = "en") -> Instant:
    return Instant("open_application", f"Open {app}", {"app": app}, language)


def _keys(key: str, description: str, said: str) -> Instant:
    language = "es" if re.search("pestaña|página", said) else "en"
    return Instant(
        "keyboard_hotkey", description, {"keys": ["ctrl", key]}, language, browser_only=True
    )
