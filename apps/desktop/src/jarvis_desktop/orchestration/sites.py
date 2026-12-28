"""Well-known websites that open at once, by name.

The addresses are fixed (sites.json). Nobody can put another one in: not a caller, not the
AI, not a web page. So these need no question; every other address still does.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from urllib.parse import quote, quote_plus


@dataclass(frozen=True)
class Site:
    site_id: str
    url: str
    say: tuple[str, ...]
    programs: tuple[str, ...]  # app ids that people mean instead, if they are installed
    search: str = ""  # the address of a search, with {} for the words
    always: bool = False  # people mean the website, also where an app has this name

    def address(self, words: str = "") -> str:
        if not (words and self.search):
            return self.url
        in_path = "?" not in self.search  # there a "+" is no space
        return self.search.format(quote(words, safe="") if in_path else quote_plus(words))


@cache
def all_sites() -> dict[str, Site]:
    path = Path(__file__).with_name("sites.json")
    return {
        site_id: Site(
            site_id,
            row["url"],
            tuple(row["say"]),
            (site_id, *row.get("programs", ())),
            row.get("search", ""),
            row.get("always", False),
        )
        for site_id, row in json.loads(path.read_text(encoding="utf-8")).items()
    }
