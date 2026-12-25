"""Reads the controls of a window by name through Windows UI Automation.

This is the interface screen readers use: real button names, text-box contents
and check-box states, straight from the program. It only reads; clicks still go
through the normal mouse path with all its checks.
"""

from __future__ import annotations

import contextlib
import sys
from collections.abc import Callable
from typing import Any

from jarvis_desktop.text import whole
from jarvis_desktop.tools.com_worker import ComWorker
from jarvis_desktop.tools.desktop import Rect, UiElement

READ_TIMEOUT_S = 3.0
MAX_TEXT = 160
TEXT_TIMEOUT_S = 6.0
MAX_DOCUMENTS = 40
MAX_RAW = 400_000  # characters of one document, blanks included
MAX_DEPTH = 200
SHORT_TEXT = 200  # less than this is a search box rather than a document
_CUIAUTOMATION = "{ff48dba4-60ef-4201-aa87-54103eef594e}"
_TREE_DESCENDANTS = 4

# UI Automation control type id -> short role name. Containers and decorations
# (panes, groups, scroll bars, ...) are left out: they are not useful targets.
ROLES: dict[int, str] = {
    50000: "button",
    50002: "checkbox",
    50003: "combobox",
    50004: "edit",
    50005: "link",
    50007: "listitem",
    50011: "menuitem",
    50013: "radio",
    50015: "slider",
    50019: "tab",
    50020: "text",
    50024: "treeitem",
    50029: "cell",
    50030: "document",
    50031: "splitbutton",
}

_RECT, _TYPE, _NAME, _ENABLED, _AUTOMATION_ID = 30001, 30003, 30005, 30010, 30011
_PASSWORD, _OFFSCREEN, _VALUE, _SELECTED, _TOGGLE = 30019, 30022, 30045, 30079, 30086
_HAS_TEXT, _TEXT_PATTERN = 30040, 10014
_EDIT, _DOCUMENT = 50004, 50030
_PROPERTIES = (
    _RECT,
    _TYPE,
    _NAME,
    _ENABLED,
    _AUTOMATION_ID,
    _PASSWORD,
    _VALUE,
    _SELECTED,
    _TOGGLE,
)


def _clean(value: Any) -> str:
    text = " ".join(whole(str(value or "")).split())
    return text if len(text) <= MAX_TEXT else text[: MAX_TEXT - 1] + "…"


def _tidy(text: Any) -> str:
    """One line per paragraph; pictures and other objects leave a U+FFFC behind."""
    lines = (
        " ".join(line.replace("\ufffc", " ").split())
        for line in whole(str(text or "")).splitlines()
    )
    return "\n".join(line for line in lines if line)


def _units(text: str) -> int:
    """The length as Windows counts it: an emoji is two."""
    return len(text) + sum(c > "\uffff" for c in text)


def document_text(get: Callable[[int], str], limit: int) -> str:
    """The first ``limit`` tidy characters. Pages are full of blanks that tidying takes
    away, so more is asked for until there is enough or nothing is left."""
    ask = limit
    while True:
        raw = get(ask) or ""
        text = _tidy(raw)
        if len(text) >= limit or _units(raw) < ask or ask >= MAX_RAW:
            return text
        ask = min(ask * 4, MAX_RAW)


class UiaReader:
    def __init__(self, worker: ComWorker) -> None:
        self._worker = worker
        self._automation: Any = None
        self._cache: Any = None
        self._condition: Any = None

    def read(self, hwnd: int, limit: int) -> list[UiElement]:
        return self._worker.call(lambda: self._read(hwnd, limit), READ_TIMEOUT_S)

    def text(self, hwnd: int, limit: int) -> str:
        """The text of a window's document, also what is scrolled out of sight."""
        return self._worker.call(lambda: self._text(hwnd, limit), TEXT_TIMEOUT_S)

    def page_addresses(self, hwnd: int) -> list[str]:
        return self._worker.call(lambda: self._page_addresses(hwnd), READ_TIMEOUT_S)

    def _page_addresses(self, hwnd: int) -> list[str]:
        """The browser gives each page as a document whose value is its address.

        Only the outermost documents count: a page can put documents of its own, with
        any value, inside. The address bar is not used, because it also shows what was
        typed but not opened, and a page can contain a box that looks just like it.
        """
        if self._automation is None:
            self._connect()
        automation = self._automation
        root = automation.ElementFromHandle(hwnd)
        shown = automation.CreateAndCondition(
            automation.CreatePropertyCondition(_TYPE, _DOCUMENT),
            automation.CreatePropertyCondition(_OFFSCREEN, False),
        )
        found = root.FindAll(_TREE_DESCENDANTS, shown)
        if found.Length > MAX_DOCUMENTS:
            return []
        return [
            str(found.GetElement(i).GetCurrentPropertyValue(_VALUE) or "")
            for i in range(found.Length)
            if not self._inside_document(found.GetElement(i), root)
        ]

    def _inside_document(self, element: Any, root: Any) -> bool:
        walker = self._automation.RawViewWalker
        for _ in range(MAX_DEPTH):
            element = walker.GetParentElement(element)
            if not element or self._automation.CompareElements(element, root):
                return False
            if element.CurrentControlType == _DOCUMENT:
                return True
        raise RuntimeError("page is nested too deeply")

    def _text(self, hwnd: int, limit: int) -> str:
        if self._automation is None:
            self._connect()
        automation = self._automation
        import comtypes.gen.UIAutomationClient as client

        readable = automation.CreateAndCondition(
            automation.CreatePropertyCondition(_HAS_TEXT, True),
            automation.CreatePropertyCondition(_PASSWORD, False),
        )
        root = automation.ElementFromHandle(hwnd)
        best = ""
        # A browser has the page and its address bar: the longest text is the page.
        found = root.FindAll(_TREE_DESCENDANTS, readable)
        for i in range(min(found.Length, MAX_DOCUMENTS)):
            with contextlib.suppress(Exception):
                pattern = found.GetElement(i).GetCurrentPattern(_TEXT_PATTERN)
                pattern = pattern.QueryInterface(client.IUIAutomationTextPattern)
                best = max(best, document_text(pattern.DocumentRange.GetText, limit), key=len)
        # Plain text boxes have no document, but all of their text as a value.
        boxes = automation.CreateAndCondition(
            automation.CreateOrCondition(
                automation.CreatePropertyCondition(_TYPE, _EDIT),
                automation.CreatePropertyCondition(_TYPE, _DOCUMENT),
            ),
            automation.CreatePropertyCondition(_PASSWORD, False),
        )
        found = root.FindAll(_TREE_DESCENDANTS, boxes)
        for i in range(min(found.Length, MAX_DOCUMENTS)):
            with contextlib.suppress(Exception):
                value = found.GetElement(i).GetCurrentPropertyValue(_VALUE)
                best = max(best, _tidy(value), key=len)
        if len(best) >= SHORT_TEXT:
            return best[:limit]
        # Programs without a document still name their labels.
        labels = [e.value or e.name for e in self._read(hwnd, 400) if e.role != "button"]
        listed = "\n".join(dict.fromkeys(t for t in labels if t and t != "(password, hidden)"))
        return max(best, listed, key=len)[:limit]

    def _connect(self) -> None:
        # MTA: this thread has no message loop. Must be set before the import.
        sys.coinit_flags = 0  # type: ignore[attr-defined]
        import comtypes.client

        module: Any = comtypes.client.GetModule("UIAutomationCore.dll")
        automation = comtypes.client.CreateObject(_CUIAUTOMATION, interface=module.IUIAutomation)
        cache = automation.CreateCacheRequest()
        for prop in _PROPERTIES:
            cache.AddProperty(prop)
        cache.AutomationElementMode = 0  # copies of the values only: much faster
        roles = automation.CreatePropertyCondition(_TYPE, next(iter(ROLES)))
        for role_id in list(ROLES)[1:]:
            roles = automation.CreateOrCondition(
                roles, automation.CreatePropertyCondition(_TYPE, role_id)
            )
        visible = automation.CreatePropertyCondition(_OFFSCREEN, False)
        self._condition = automation.CreateAndCondition(visible, roles)
        self._automation, self._cache = automation, cache

    def _read(self, hwnd: int, limit: int) -> list[UiElement]:
        if self._automation is None:
            self._connect()
        root = self._automation.ElementFromHandle(hwnd)
        found = root.FindAllBuildCache(_TREE_DESCENDANTS, self._condition, self._cache)
        out: list[UiElement] = []
        for i in range(found.Length):
            if len(out) >= limit:
                break
            with contextlib.suppress(Exception):  # one odd control must not hide the rest
                element = self._convert(found.GetElement(i), len(out) + 1)
                if element is not None:
                    out.append(element)
        return out

    @staticmethod
    def _convert(raw: Any, ref: int) -> UiElement | None:
        r = raw.CachedBoundingRectangle
        rect = Rect(r.left, r.top, r.right, r.bottom)
        if rect.width <= 1 or rect.height <= 1:
            return None
        role = ROLES[raw.CachedControlType]
        name = _clean(raw.CachedName)
        value = ""
        if raw.CachedIsPassword:
            value = "(password, hidden)"
        elif role in ("edit", "document", "combobox", "slider"):
            value = _clean(raw.GetCachedPropertyValue(_VALUE))
        if not name and not value and role not in ("edit", "document", "combobox"):
            return None  # nothing to recognise it by
        state = None
        if role in ("checkbox", "button") and raw.GetCachedPropertyValue(_TOGGLE) == 1:
            state = "on"
        elif raw.GetCachedPropertyValue(_SELECTED) is True:
            state = "selected"
        return UiElement(
            ref=ref,
            role=role,
            name=name,
            value=value,
            rect=rect,
            enabled=bool(raw.CachedIsEnabled),
            state=state,
            automation_id=str(raw.CachedAutomationId or "")[:80],
        )
