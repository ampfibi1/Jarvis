"""The languages JARVIS can be set to, and its own words in them.

Without a choice JARVIS understands and answers any language, and its own words are English.
With one it listens for that language, answers in it, and its own words are in it.

In the code the words stay English: ``tr("Settings")``. The tables are in assets/words.json
(this window) and assets/app_words.json (shared with the phone app, copied by
scripts/sync_words.py). "shown" has the words of the windows, "said" the finished messages of
the agent, which are recognised by their text. A test fails when one of them lacks something.
"""

from __future__ import annotations

import json
import re
import sys
from functools import cache
from pathlib import Path

ENGLISH_NAMES = {"en": "English", "es": "Spanish", "ar": "Arabic", "hi": "Hindi"}
OWN_NAMES = {"en": "English", "es": "Español", "ar": "العربية", "hi": "हिन्दी"}
_COLUMNS = ("es", "ar", "hi")

_chosen = ""


def use(tag: str) -> None:
    """The language of the words on this PC from now on; "" for no choice."""
    global _chosen
    _chosen = tag if tag in OWN_NAMES else ""


def chosen() -> str | None:
    return _chosen or None


def right_to_left() -> bool:
    return _chosen == "ar"


def english_name(tag: str | None) -> str | None:
    """ "Spanish" for "es" and "es-MX". None for other languages, for a mix, and for Hindi
    in Latin letters: there JARVIS answers the way the user wrote."""
    if not tag or "-Latn" in tag:
        return None
    return ENGLISH_NAMES.get(tag.split("-")[0])


@cache
def words(part: str) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for name in ("app_words.json", "words.json"):
        path = Path(__file__).with_name("assets") / name
        found.update(json.loads(path.read_text(encoding="utf-8"))[part])
    return found


@cache
def table() -> dict[str, list[str]]:
    return {**words("shown"), **words("said")}


def _names_here(text: str) -> str:
    if sys.platform != "darwin":
        return text.replace("Windows", "Linux")
    text = text.replace("Windows", "macOS").replace("Ctrl+Alt", "Control+Option")
    return re.sub(r"\bPC\b", "Mac", text)


def tr(text: str, **values: object) -> str:
    """This text in the chosen language, with ``{name}`` filled in."""
    row = table().get(text) if _chosen in _COLUMNS else None
    own = row[_COLUMNS.index(_chosen)] if row else text
    if sys.platform != "win32":  # the same sentences are true there, only the names differ
        own = _names_here(own)
    return re.sub(r"\{(\w+)\}", lambda m: str(values.get(m[1], m[0])), own)


@cache
def _patterns() -> list[tuple[re.Pattern[str], str]]:
    found = []
    for text in words("said"):
        if "{" in text:
            parts = re.split(r"\{(\w+)\}", text)
            pattern = "".join(
                f"(?P<{p}>.+)" if i % 2 else re.escape(p) for i, p in enumerate(parts)
            )
            found.append((re.compile(pattern, re.S), text))
    # The most exact first; what begins with any name fits nearly everything.
    return sorted(found, key=lambda one: (one[1].startswith("{"), -len(one[1])))


def said(text: str) -> str:
    """A finished message of the agent, which writes English, in the chosen language."""
    if _chosen not in _COLUMNS or text in table():
        return tr(text)
    parts = text.split(" / ")  # what several AI services said
    if len(parts) > 1 and all(said(p) != p for p in parts):
        return " / ".join(map(said, parts))
    for pattern, key in _patterns():
        if m := pattern.fullmatch(text):
            values = m.groupdict()
            if "error" in values:  # a message in a message
                values["error"] = said(values["error"])
            return tr(key, **values)
    return text
