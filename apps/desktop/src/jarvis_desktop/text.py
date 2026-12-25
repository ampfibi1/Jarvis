"""Text from outside: windows, web pages and what the AI writes."""

from __future__ import annotations

import re

_HALF = re.compile("[\ud800-\udfff]")


def whole(text: str) -> str:
    """Without halves of characters. Whoever cuts a text in the middle of an emoji leaves
    one behind, and a text with one can be neither sent nor saved."""
    return _HALF.sub("", text)
