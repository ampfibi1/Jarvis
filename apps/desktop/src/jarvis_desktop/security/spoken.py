"""What a person says is done at once, without a question: the instruction is the permission.

Only one thing is still asked: JARVIS wants to keep a fact or a routine and the person did not
say so. A web page could plant it, and it would live longer than the task.
"""

from __future__ import annotations

import re

from jarvis_desktop.orchestration.words import REMEMBER_RE, SAVE_AS_RE

_FACT = re.compile(
    r"\b(?:remember|don'?t forget|memori[sz]e|note that|keep in mind|from now on)\b"
    r"|\b(?:recuerda|recuérdalo|no olvides|a partir de ahora|mone rakh|mone rekh|yaad rakh)",
    re.IGNORECASE,
)
_ROUTINE = re.compile(
    r"\b(?:routine|workflow|rutina)|\b(?:save|keep|store|call|remember) (?:this|that|it) "
    r"(?:as )?my\b|روتين|रूटीन|রুটিন",
    re.IGNORECASE,
)


def not_said(tool: str, words: list[str]) -> bool:
    """Whether JARVIS wants to keep something that nobody asked it to keep. ``words``: all that
    the person said in this task, and the same in English if they speak another language."""
    if tool == "remember":
        return not any(_FACT.search(w) or REMEMBER_RE.search(w) for w in words)
    if tool == "save_routine":
        return not any(_ROUTINE.search(w) or SAVE_AS_RE.search(w) for w in words)
    return False
