"""Instant commands: short, fixed phrases that need no AI at all.

"Scroll down", "open facebook" or "next tab" run at once, without a model call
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
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import cache
from pathlib import Path
from typing import Any

from jarvis_desktop.orchestration import nicknames
from jarvis_desktop.orchestration.sites import all_sites

SCROLL_NOTCHES = 5
MAX_NOTCHES = 20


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


def phrases() -> list[str]:
    """The fixed phrases, in all languages."""
    return list(_phrasebook())


def done_word(language: str | None) -> str:
    """ "Done" in this language, or in English."""
    book = _phrases()
    language = language or "en"
    base = "en" if "-Latn" in language else language.split("-")[0]  # Bangla in Latin letters
    row = book.get(language) or book.get(base) or book["en"]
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

_SITE_AND_WORDS = (
    re.compile(
        r"(?:open|open up|go to|launch|start) (?P<site>.+?) and (?:then )?"
        r"(?:search|look|find)(?: for| up)? (?P<words>.+)"
    ),
    re.compile(r"search (?:on |in )?(?P<site>.+?) for (?P<words>.+)"),
    re.compile(
        r"(?:search|look|find)(?: for| up)? (?P<words>.+) (?:on|in|at) (?:the )?(?P<site>.+?)"
    ),
)
_WORDS_ONLY = re.compile(r"(?:search for|search|look up|google) (?P<words>.+)")
# "and" may be part of the words ("romeo and juliet"), or begin the next wish.
_AND_THEN = re.compile(
    r"\b(?:and|then) (?:then )?(?:open|play|click|select|choose|buy|order|send|read|tell|show|"
    r"download|write|copy|save|summari[sz]e|give|find|pick|go|watch|add|book|compare|call|email|"
    r"message|put|make|scroll|close|share|print|type|sort|filter|like|subscribe|follow|pause|"
    r"stop|start|mute|turn|check|comment|reply|post|translate|calculate|explain)\b"
    # Two words or more after it are rather a wish than a name.
    r"|\band \S+ \S|\bthen\b"
)
_A_FILE = re.compile(r"\.[a-z][a-z0-9]{1,4}\b")
_PLACE = re.compile(r"\b(?:in|on|from|at|inside|with|using|via) ")
# Something on this PC or on this page, not on the web.
_NOT_THE_WEB = re.compile(
    r"^(?:my|this|these|that|it|him|her|them|for)\b|\b(?:in|on|from|inside) (?:my|this|here)\b"
    r"|\b(?:in|on|from|inside) (?:the )?(?:pc|computer|laptop|files?|folders?|downloads|documents|"
    r"desktop|contacts|page|screen|window|tab|settings|drive|phone|gallery|photos|mails?|email|"
    r"inbox)\b"
)
MAX_SEARCH = 200

# The words around a name that ask to open it, and their language.
BEFORE = {
    **dict.fromkeys(("open", "open up", "launch", "start", "go to"), "en"),
    **dict.fromkeys(("abre", "abrir", "abra"), "es"),
    "افتح": "ar",
}
AFTER = {
    **dict.fromkeys(("kholo", "khulo", "khol", "khulun", "khulen", "open koro", "open karo"), "en"),
    **dict.fromkeys(("chalu koro", "chalu karo", "open kar"), "en"),
    **dict.fromkeys(("খোলো", "খুলো", "খোল", "খুলুন", "খোলেন", "ওপেন করো", "চালু করো"), "bn"),
    **dict.fromkeys(("खोलो", "खोलें", "खोलिए", "खोल", "ओपन करो", "चालू करो"), "hi"),
}
_ASKS = {**BEFORE, **AFTER}
_OF_MINE = re.compile(r"^(?:(?:the|my|a|an|el|la|mi|mis|amar|mera|meri|mere|আমার|मेरा|मेरी|मेरे) )+")
_THE = re.compile(r"(?:\s?(?:টা|টি)| ta| ti| ko| को)$")  # "facebook ta kholo"
_APP = re.compile(r" (?:app|application|software|program|অ্যাপ|সফটওয়্যার|ऐप|सॉफ्टवेयर)$")
_ON_THE_WEB = re.compile(
    r"(?:(?:\.| dot )com)?(?: web ?site| site)?(?: (?:in|on) (?:the|my) (?:web|browser))?$"
)


def heard_as(name: str) -> str:
    """A name without what cannot be heard: "What's-App" is "whats app"."""
    name = unicodedata.normalize("NFC", normalize(name)).replace("'", "")
    return " ".join(re.sub(r"[-_.,:;/\\()&|\"]+", " ", name).split())


def names(
    apps: Collection[str],
    browsers: Sequence[str] = (),
    learned: Mapping[str, Sequence[str]] | None = None,
    titles: Mapping[str, str] | None = None,
    app_first: bool = False,
) -> dict[str, Instant]:
    """What can be opened on this PC, by every name it goes by.

    ``titles`` are the names shown to people, ``learned`` those the AI made (app_names.py).
    The strongest comes first and keeps its name. If two on one level share a name, nobody
    gets it: the model finds out what is meant.
    """
    book: dict[str, Instant | None] = {}

    def add(level: Iterable[tuple[str, Instant]]) -> None:
        here: dict[str, Instant | None] = {}
        for name, what in level:
            name = heard_as(name)
            if name:
                here[name] = what if here.get(name, what) == what else None
        for name, found in here.items():
            book.setdefault(name, found)

    def called(more: Mapping[str, Sequence[str]]) -> Iterable[tuple[str, Instant]]:
        return ((name, _open(app)) for app, said in more.items() if app in apps for name in said)

    sites = all_sites().values()
    manager = nicknames.file_manager(apps)
    fixed = [(name, _site(s.site_id)) for s in sites if s.always for name in s.say]
    if manager is not None:
        fixed += [(name, _open(manager)) for name in nicknames.FILES]
    if not app_first:
        add(fixed)
    add((app, _open(app)) for app in apps)
    add((title, _open(app)) for app, title in (titles or {}).items() if app in apps)
    add(fixed)
    if browsers:
        add((name, _open(browsers[0])) for name in nicknames.BROWSER)
    for site in sites:
        program = next((p for p in site.programs if p in apps), None)
        what = _open(program) if program else _site(site.site_id)
        add((name, what) for name in site.say)
    add(called(nicknames.common()))
    add(called(learned or {}))
    add((name, _open(app)) for app in apps for name in nicknames.shorter(app))
    return {name: found for name, found in book.items() if found is not None}


@cache
def _sites_only() -> dict[str, Instant]:
    return {heard_as(name): _site(s.site_id) for s in all_sites().values() for name in s.say}


def _asked_for(said: str) -> tuple[str, str] | None:
    """(name, language) if this is "open ..." in one of the languages."""
    for word in sorted(_ASKS, key=len, reverse=True):
        if said.startswith(word + " "):
            return said[len(word) + 1 :], _ASKS[word]
    for word in sorted(AFTER, key=len, reverse=True):
        if said.endswith(" " + word):
            return _THE.sub("", said[: -len(word) - 1]), AFTER[word]
    return None


@cache
def _well_known_apps() -> frozenset[str]:
    return frozenset(heard_as(n) for app, say in nicknames.common().items() for n in (app, *say))


def _is_an_app(name: str) -> bool:
    """Also one that this PC does not have: the person means it, and not the web."""
    return heard_as(_APP.sub("", _OF_MINE.sub("", name))) in _well_known_apps()


def _search(said: str, openable: Mapping[str, Instant], browsers: Sequence[str]) -> Instant | None:
    """ "Search cats on YouTube": well-known sites show their results at a known address."""

    def where(name: str) -> str | None:
        name = heard_as(_OF_MINE.sub("", name))
        if name in map(heard_as, (*nicknames.BROWSER, *browsers[:1])):
            return "google"
        found = _sites_only().get(name)
        return str(found.args["site"]) if found else None

    site, words = None, ""
    for form in _SITE_AND_WORDS:
        if (m := form.fullmatch(said)) and (site := where(m["site"])):
            words = m["words"]
            break
    if site is None and (m := _WORDS_ONLY.fullmatch(said)):
        if heard_as(said) in openable or heard_as(m["words"]) in _sites_only():
            return None  # "Google Maps", "search Google"
        site, words = "google", _ON_THE_WEB.sub("", m["words"])
    words = words.strip()
    if site is None or not words or len(words) > MAX_SEARCH or not all_sites()[site].search:
        return None
    if _AND_THEN.search(words) or _NOT_THE_WEB.search(words) or _A_FILE.search(words):
        return None
    for place in _PLACE.finditer(words):  # "budget in excel" is for the app
        if _opens(words[place.end() :], openable) or _is_an_app(words[place.end() :]):
            return None
    return Instant("open_website", f"Search {site}", {"site": site, "search": words})


def _opens(name: str, book: Mapping[str, Instant]) -> Instant | None:
    """The whole name has to fit: "open my report" is for the model."""
    return book.get(heard_as(name)) or book.get(heard_as(_OF_MINE.sub("", name)))


def match(
    text: str,
    apps: Collection[str],
    browsers: Sequence[str] = (),
    learned: Mapping[str, Sequence[str]] | None = None,
    titles: Mapping[str, str] | None = None,
) -> Instant | None:
    """The instant command this whole request is, or None (a task for the model).

    ``apps`` are the app ids that can be opened, ``browsers`` those that are browsers, the
    person's own one first. For the rest see ``names``.
    """
    said = normalize(text)
    hit = _phrasebook().get(said)
    if hit is not None:
        command, language = hit
        if command in ("up", "down"):
            return _scroll(command, SCROLL_NOTCHES, language)
        if command == "calculator":
            return _open("calculator", language) if "calculator" in apps else None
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
    openable = names(apps, browsers, learned, titles)
    if search := _search(said, openable, browsers):
        return search
    asked = _asked_for(said)
    if asked is None:
        return None
    name, language = asked
    found = _opens(name, openable)
    if found is None and (bare := _APP.sub("", name)) != name:
        found = _opens(bare, names(apps, browsers, learned, titles, app_first=True))
    if found is None and (bare := _ON_THE_WEB.sub("", name)) != name:
        found = _opens(bare, _sites_only())
    return replace(found, language=language) if found else None


def _scroll(direction: str, notches: int, language: str = "en") -> Instant:
    amount = max(1, notches) * (1 if direction == "up" else -1)
    return Instant("mouse_scroll", f"Scroll {direction}", {"notches": amount}, language)


def _open(app: str, language: str = "en") -> Instant:
    return Instant("open_application", f"Open {app}", {"app": app}, language)


def _site(site_id: str) -> Instant:
    return Instant("open_website", f"Open {site_id}", {"site": site_id})


def _keys(key: str, description: str, said: str) -> Instant:
    language = "es" if re.search("pestaña|página", said) else "en"
    return Instant(
        "keyboard_hotkey", description, {"keys": ["ctrl", key]}, language, browser_only=True
    )
