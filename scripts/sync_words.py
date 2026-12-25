"""Copy the words the phone app knows into the PC program.

    python scripts/sync_words.py

"Stop" in about 40 languages, the few sentences JARVIS says itself, and which voice reads
which language are the same on the phone and on the PC. Change them only in the app
(stopWords.ts, spoken.ts and words.json), then run this. A test fails when the two differ.
"""

import json
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STOP = ROOT / "apps/mobile/src/features/voice/stopWords.ts"
SPOKEN = ROOT / "apps/mobile/src/i18n/spoken.ts"
APP_WORDS = ROOT / "apps/mobile/src/i18n/words.json"
COPY = ROOT / "apps/desktop/src/jarvis_desktop/assets/voice_words.json"

_STRING = r"'((?:[^'\\]|\\.)*)'|\"((?:[^\"\\]|\\.)*)\""


def _strings(text: str) -> list[str]:
    text = re.sub(r"^\s*//.*$", "", text, flags=re.M)
    return [a or b for a, b in re.findall(_STRING, text)]


def _block(text: str, start: str, end: str) -> str:
    begin = text.index(start) + len(start)
    return text[begin : text.index(end, begin)]


def _pairs(text: str) -> dict[str, str]:
    found = re.findall(rf"(?:'([\w-]+)'|([\w-]+)):\s*(?:{_STRING})", text)
    return {a or b: c or d for a, b, c, d in found}


def words() -> dict[str, object]:
    stop, spoken = STOP.read_text(encoding="utf-8"), SPOKEN.read_text(encoding="utf-8")
    phrases = {}
    for line in _block(spoken, "SPOKEN: Record<string, Spoken> = {", "\n};").splitlines():
        if m := re.match(r"\s*(?:'([\w-]+)'|(\w+)): \{(.*)\},?\s*$", line):
            phrases[m[1] or m[2]] = _pairs(m[3])
    return {
        "stop": sorted(set(_strings(_block(stop, "const CORE = new Set([", "]);")))),
        "around_stop": sorted(set(_strings(_block(stop, "const FILLER = new Set([", "]);")))),
        "stop_phrases": sorted(_strings(_block(stop, "const PHRASES = new Set([", "]);"))),
        "spoken": phrases,
        "alias": _pairs(_block(spoken, "const ALIAS: Record<string, string> = {", "}")),
        "voice": _pairs(_block(spoken, "const VOICE: Record<string, string> = {", "}")),
    }


if __name__ == "__main__":
    text = json.dumps(words(), ensure_ascii=False, indent=1)
    COPY.write_text(text + "\n", encoding="utf-8", newline="\n")
    shutil.copyfile(APP_WORDS, COPY.with_name("app_words.json"))
