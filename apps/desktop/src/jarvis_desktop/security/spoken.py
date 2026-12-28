"""What a person says is done at once, without a question: the instruction is the permission.

JARVIS keeps something for later only if the person said so. Otherwise a web page could plant
a fact or a routine that lives longer than the task. That is refused, not asked.
"""

from __future__ import annotations

import re

from jarvis_desktop.orchestration.words import REMEMBER_RE, SAVE_AS_RE

_KEEP = re.compile(
    r"\b(?:remember|don'?t forget|memori[sz]e|keep|save|store|routine|workflow|note that)\b",
    re.IGNORECASE,
)


def not_said(tool: str, words: list[str]) -> str | None:
    """Why this step is not done, or None. ``words``: all that the person said in this task,
    and the same in English if they speak another language."""
    if tool not in ("remember", "save_routine"):
        return None
    if any(_KEEP.search(w) or REMEMBER_RE.search(w) or SAVE_AS_RE.search(w) for w in words):
        return None
    return "the user did not ask to keep this; go on without it"
