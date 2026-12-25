"""What JARVIS itself says and listens for in many languages: the same as on the phone.

The words come from the app, see scripts/sync_words.py.
"""

from __future__ import annotations

import functools
import json
import re
import unicodedata
from pathlib import Path
from typing import Any, Literal

Phrase = Literal["done", "stopped", "failed", "needInfo", "needOk"]

_MOST_WORDS = 6
# How Unicode names the letters, the language they usually mean, others written with them.
_SCRIPTS: dict[str, tuple[str, frozenset[str]]] = {
    name: (main, frozenset(others.split()))
    for name, main, others in (
        ("BENGALI", "bn", "as"),
        ("DEVANAGARI", "hi", "mr ne sa"),
        ("ARABIC", "ar", "ur fa ps sd ug ckb"),
        ("HEBREW", "he", "yi"),
        ("CYRILLIC", "ru", "uk bg sr mk be kk ky mn tg tt"),
        ("GREEK", "el", ""),
        ("HIRAGANA", "ja", ""),
        ("HANGUL", "ko", ""),
        ("CJK", "zh", "ja yue"),
        ("THAI", "th", ""),
        ("TAMIL", "ta", ""),
        ("TELUGU", "te", ""),
        ("GUJARATI", "gu", ""),
        ("GURMUKHI", "pa", ""),
        ("KANNADA", "kn", ""),
        ("MALAYALAM", "ml", ""),
        ("SINHALA", "si", ""),
        ("KHMER", "km", ""),
        ("MYANMAR", "my", ""),
        ("LAO", "lo", ""),
        ("GEORGIAN", "ka", ""),
        ("ARMENIAN", "hy", ""),
        ("ETHIOPIC", "am", "ti"),
    )
}
_NOT_LATIN = {main for main, _o in _SCRIPTS.values()}.union(*(o for _m, o in _SCRIPTS.values()))
_ENGLISH = re.compile(
    r"\b(the|is|was|not|could|can't|couldn't|your|you|this|that|with|and|of)\b", re.I
)


@functools.cache
def _words() -> dict[str, Any]:
    path = Path(__file__).parent.parent / "assets" / "voice_words.json"
    words: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return words


def is_stop(said: str) -> bool:
    """True only when all of it means "stop": "stop the music" is an ordinary task."""
    text = unicodedata.normalize("NFC", said).lower()
    text = "".join(" " if unicodedata.category(c)[0] in "PS" else c for c in text)
    parts = text.split()
    w = _words()
    if " ".join(parts) in w["stop_phrases"]:
        return True
    if not 0 < len(parts) <= _MOST_WORDS:
        return False
    core = [p in w["stop"] for p in parts]
    return any(core) and all(c or p in w["around_stop"] for c, p in zip(core, parts, strict=True))


def say(phrase: Phrase, language: str | None) -> str:
    w = _words()
    tag = w["alias"].get(language, language) or "en"
    base = tag if tag.endswith("-Latn") else tag.split("-")[0]
    spoken = w["spoken"]
    row = spoken.get(tag) or spoken.get(w["alias"].get(base, base)) or spoken["en"]
    return str(row[phrase])


def voice_for(text: str, language: str | None) -> str:
    """The language that should read this. What is written decides, not only what was
    spoken: an English message read by a Bangla voice cannot be understood."""
    voices: dict[str, str] = _words()["voice"]
    tag = language if language and language not in ("mixed", "banglish") else "en"
    base = tag.split("-")[0]
    letters = [c for c in text if c.isalpha()]
    count: dict[str, int] = {}
    for c in letters:
        script = unicodedata.name(c, "").split(" ")[0].split("-")[0]
        if script == "KATAKANA":  # Japanese is written in both
            script = "HIRAGANA"
        if script in _SCRIPTS:
            count[script] = count.get(script, 0) + 1
    # Enough of it to matter; names of apps are often in Latin letters.
    for script, (main, others) in _SCRIPTS.items():
        if count.get(script, 0) * 4 >= max(len(letters), 1):
            code = tag if base == main or base in others else main
            return voices.get(code) or voices.get(code.split("-")[0]) or code
    if letters and (base in _NOT_LATIN or len(_ENGLISH.findall(text)) >= 2):
        return "en-US"
    if re.fullmatch(r"[a-z]{2,3}-[A-Z]{2}", tag):
        return tag
    return voices.get(tag) or voices.get(base) or tag
