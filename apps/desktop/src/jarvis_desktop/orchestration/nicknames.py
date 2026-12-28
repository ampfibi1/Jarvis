"""What people call an app when they do not know its exact name.

This works on every PC without an AI: a short list for common apps (nicknames.json), and
rules for all others. The names that the connected AI makes for the apps of this PC come
from app_names.py.
"""

from __future__ import annotations

import json
import re
from collections.abc import Collection, Iterator
from functools import cache
from pathlib import Path

# The one that shows the files, on Windows, a Mac and the desktops of Linux.
FILE_MANAGERS = (
    "file-explorer",
    "finder",
    "dolphin",
    "nemo",
    "thunar",
    "caja",
    "pcmanfm",
    "file-manager",
    "files",
)
FILES = (
    *("file", "files", "folder", "folders", "file manager", "file explorer", "explorer"),
    *("windows explorer", "documents folder", "my computer", "this pc", "computer files"),
    *("ফাইল", "ফোল্ডার", "फाइल", "फ़ाइल", "फोल्डर", "archivo", "archivos", "الملفات"),
)
BROWSER: tuple[str, ...] = (
    "browser",
    "web browser",
    "internet browser",
    "default browser",
    "internet",
)
BROWSER += ("ব্রাউজার", "ब्राउज़र", "ब्राउजर", "navegador", "المتصفح")

_MAKER = re.compile(r"^(?:microsoft|google|adobe|windows|apple|hp|dell|lenovo|asus|acer|ms)-")
_ENDING = re.compile(r"-(?:v?\d[\d-]*|new|classic|desktop|app|x64|64-bit)$")


@cache
def common() -> dict[str, tuple[str, ...]]:
    path = Path(__file__).with_name("nicknames.json")
    return {k: tuple(v) for k, v in json.loads(path.read_text(encoding="utf-8")).items()}


def file_manager(apps: Collection[str]) -> str | None:
    return next((a for a in FILE_MANAGERS if a in apps), None)


def shorter(app_id: str) -> Iterator[str]:
    """Without its maker, its year or both: "adobe-photoshop-2026" is "photoshop"."""
    bare = app_id
    while (cut := _ENDING.sub("", bare)) != bare:
        bare = cut
    for name in (bare, _MAKER.sub("", app_id), _MAKER.sub("", bare)):
        if name != app_id and len(name) > 1:
            yield name.replace("-", " ")
