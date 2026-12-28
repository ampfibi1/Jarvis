"""What JARVIS still asks when a person said the task themselves.

Somebody who speaks to the PC, or uses a phone they connected, has said what they want: it is
done at once. A question comes only before something that cannot be undone (send, pay,
delete), something that goes on after the task (a fact to keep), and in the windows that
protect the PC. The names of buttons and windows come from the programs, not from the AI.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any
from urllib.parse import urlsplit

from jarvis_desktop.orchestration.words import REMEMBER_RE, RISKY_CLICK_RE, SAVE_AS_RE
from jarvis_desktop.tools.desktop import UiElement

# A name this long is a title in a list, such as a video about deleting files.
LONG_NAME = 30
LONG_ADDRESS = 150  # as a search needs; more could carry away what is on the screen
_TITLES = frozenset({"link", "list item", "listitem", "row", "heading"})

# A box in which Enter only looks for something.
_SEARCH = re.compile(
    r"\b(?:search|find|address|url|look up|busca|buscar|búsqueda|pesquisa\w*|recherche\w*|"
    r"suche\w*|suchen|adresse|dirección|cerca|ricerca|zoek\w*|szukaj|wyszukaj|hledat|hľadať|"
    r"keresés|căutare|caută|sök|søg|søk|haku|hae|ara|arama|cari|tìm|tìm kiếm|поиск|найти|"
    r"искать|пошук|знайти|търсене|αναζήτηση)\b"
    r"|খুঁজ|খোঁজ|অনুসন্ধান|সার্চ|खोज|सर्च|تلاش|بحث|جستجو|חיפוש|חפש|搜索|搜尋|搜寻|查找|检索|検索|"
    r"검색|찾기|ค้นหา|தேடு|వెతుకు|શોધ|ਖੋਜ",
    re.IGNORECASE,
)
# Where Enter sends what was written to somebody.
_MESSENGERS = re.compile(
    r"whatsapp|telegram|signal|discord|slack|teams|outlook|olk|thunderbird|messenger|messages|"
    r"skype|viber|wechat|weixin|kakaotalk|zalo|^line$|^mail$|evolution|geary|^element|"
    r"mail\.google|facebook\.com|instagram\.com|linkedin\.com|mail\.yahoo|proton\.me"
    r"|//(?:www\.)?(?:x|twitter)\.com"
)


def sends_messages(place: str) -> bool:
    """``place``: the program in front, or the address of the page in it."""
    return _MESSENGERS.search(place.lower().removesuffix(".exe")) is not None


def cannot_undo(
    tool: str,
    args: dict[str, Any],
    words: str,
    instruction: str,
    targets: Sequence[UiElement] = (),
    box: str = "",
    place: str = "",
    known_hosts: frozenset[str] = frozenset(),
) -> str | None:
    """Why this step needs an OK, or None.

    ``words``: how the AI describes the step. ``instruction``: what the person said.
    ``box``: the text box that was used last. ``place``: see sends_messages.
    """
    if tool in ("click_element", "click_sequence", "mouse_click"):
        names = [e.name for e in targets if e.role not in _TITLES or len(e.name) <= LONG_NAME]
        if RISKY_CLICK_RE.search(" | ".join([words, *names])):
            return "this click may send, submit, buy or delete something"
    elif tool == "keyboard_press":
        key = args.get("key")
        if key == "delete":
            return "this key can delete what is selected"
        sends = sends_messages(place) or RISKY_CLICK_RE.search(f"{words} | {instruction}")
        if key == "enter" and sends and not _SEARCH.search(box):
            return "Enter may send or submit this"
        if key == "space" and RISKY_CLICK_RE.search(words):
            return "this key can press the focused button"
    elif tool == "keyboard_hotkey":
        if args.get("keys") == ["ctrl", "enter"]:
            return "these keys send or submit in many programs"
    elif tool == "open_url":
        url = str(args.get("url", ""))
        host = (urlsplit(url).hostname or "").lower()
        if host not in known_hosts and len(url) > LONG_ADDRESS:
            return f"the long address of {host or 'this site'} can share data"
    elif tool == "remember":
        if not REMEMBER_RE.search(instruction):
            return "JARVIS will keep this fact on the PC and use it in later tasks"
    elif tool == "save_routine":
        if not SAVE_AS_RE.search(instruction):
            return "JARVIS will repeat these steps when you say this name"
    elif tool == "forget":
        return "JARVIS will forget this fact"
    return None
