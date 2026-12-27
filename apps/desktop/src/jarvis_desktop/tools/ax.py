"""Reads the controls of a window by name on a Mac, the way VoiceOver does (Accessibility).

Like `uia` on Windows it only reads: names of buttons, contents of text boxes and the
address of a web page, straight from the program. Clicks go through the mouse.
"""

from __future__ import annotations

import contextlib
import ctypes
import logging
import threading
import time
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

from jarvis_desktop.tools.desktop import Rect, UiElement, WindowInfo
from jarvis_desktop.tools.uia import MAX_DOCUMENTS, SHORT_TEXT, _clean, _tidy

log = logging.getLogger(__name__)

READ_TIMEOUT_S = 3.0
TEXT_TIMEOUT_S = 6.0
ANSWER_TIMEOUT_S = 1.0  # of a program that hangs, for one question
MAX_NODES = 4000
_OPENS_UP_S = 1.5

# Accessibility role -> the same short names as on Windows.
ROLES: dict[str, str] = {
    "AXButton": "button",
    "AXMenuButton": "button",
    "AXDisclosureTriangle": "button",
    "AXPopUpButton": "combobox",
    "AXComboBox": "combobox",
    "AXCheckBox": "checkbox",
    "AXRadioButton": "radio",
    "AXTextField": "edit",
    "AXTextArea": "edit",
    "AXStaticText": "text",
    "AXLink": "link",
    "AXMenuItem": "menuitem",
    "AXMenuBarItem": "menuitem",
    "AXSlider": "slider",
    "AXCell": "cell",
    "AXRow": "listitem",
    "AXWebArea": "document",
}
_ASKED = (
    "AXRole",
    "AXSubrole",
    "AXTitle",
    "AXDescription",
    "AXValue",
    "AXPosition",
    "AXSize",
    "AXEnabled",
    "AXSelected",
    "AXChildren",
    "AXPlaceholderValue",
    "AXHelp",
    "AXRoleDescription",
    "AXIdentifier",
    "AXTitleUIElement",
    "AXURL",
)
# The round buttons of a window have no name, only a description of what they are.
_NAMED_BY_KIND = {
    "AXCloseButton",
    "AXMinimizeButton",
    "AXZoomButton",
    "AXFullScreenButton",
    "AXToolbarButton",
    "AXSearchField",
}


@dataclass
class Node:
    told: Mapping[str, Any]
    rect: Rect
    children: list[Any] = field(default_factory=list)

    @property
    def role(self) -> str:
        return str(self.told.get("AXRole") or "")

    @property
    def subrole(self) -> str:
        return str(self.told.get("AXSubrole") or "")

    @property
    def secret(self) -> bool:
        return self.subrole == "AXSecureTextField"

    @property
    def value(self) -> str:
        found = self.told.get("AXValue")
        return "" if found is None or isinstance(found, bool) else str(found)

    @property
    def name(self) -> str:
        """The first name it has; a text is its own name."""
        if self.role == "AXStaticText":
            return self.value or str(self.told.get("AXTitle") or "")
        for what in ("AXTitle", "AXDescription", "AXTitleUIElement", "AXPlaceholderValue"):
            if found := self.told.get(what):
                return str(found)
        if self.subrole in _NAMED_BY_KIND and (kind := self.told.get("AXRoleDescription")):
            return str(kind)
        return str(self.told.get("AXHelp") or "")


def element(node: Node, ref: int, inside: str = "") -> UiElement | None:
    """``inside``: the words in it, for a row that has no name of its own."""
    role = ROLES.get(node.role)
    if role is None or node.rect.width <= 1 or node.rect.height <= 1:
        return None
    if role == "radio" and node.subrole == "AXTabButton":
        role = "tab"
    name = _clean(node.name or inside)
    value = ""
    if node.secret:
        value = "(password, hidden)"
    elif role in ("edit", "combobox", "slider"):
        value = _clean(node.value)
    if not name and not value and role not in ("edit", "document", "combobox"):
        return None
    state = None
    if role == "checkbox" and node.value not in ("", "0", "False"):
        state = "on"
    elif node.told.get("AXSelected") or (role in ("radio", "tab") and node.value == "1"):
        state = "selected"
    return UiElement(
        ref=ref,
        role=role,
        name=name,
        value=value,
        rect=node.rect,
        enabled=node.told.get("AXEnabled") is not False,
        state=state,
        automation_id=str(node.told.get("AXIdentifier") or ""),
    )


def outside(rect: Rect, window: Rect) -> bool:
    """Nothing of it can be seen. What has no size may still hold something that has."""
    if rect.width <= 0 or rect.height <= 0:
        return False
    return (
        rect.right <= window.left
        or rect.left >= window.right
        or rect.bottom <= window.top
        or rect.top >= window.bottom
    )


@lru_cache(maxsize=1)
def _services() -> Any:  # pragma: no cover - Mac only
    where = "/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices"
    return ctypes.CDLL(where)


def window_id(window: Any) -> int:  # pragma: no cover - Mac only
    """The number that the window has in the list of all windows; 0 if there is none."""
    import objc

    number = ctypes.c_uint32(0)
    ask = _services()._AXUIElementGetWindow
    failed = ask(ctypes.c_void_p(objc.pyobjc_id(window)), ctypes.byref(number))
    return 0 if failed else number.value


class AxReader:  # pragma: no cover - needs a real Mac
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._opened: set[int] = set()

    # -- questions to a program ----------------------------------------------------
    def app(self, pid: int) -> Any:
        import ApplicationServices as ax

        app = ax.AXUIElementCreateApplication(pid)
        ax.AXUIElementSetMessagingTimeout(app, ANSWER_TIMEOUT_S)
        return app

    def ask(self, element: Any, what: str) -> Any:
        import ApplicationServices as ax

        failed, found = ax.AXUIElementCopyAttributeValue(element, what, None)
        return None if failed else found

    def set(self, element: Any, what: str, value: Any) -> bool:
        import ApplicationServices as ax

        return not ax.AXUIElementSetAttributeValue(element, what, value)

    def do(self, element: Any, action: str) -> bool:
        import ApplicationServices as ax

        return not ax.AXUIElementPerformAction(element, action)

    def _plain(self, value: Any) -> Any:
        """Points and sizes as pairs, and None for "it has none"."""
        import ApplicationServices as ax

        if value is None or ax.CFGetTypeID(value) != ax.AXValueGetTypeID():
            return value
        kind = ax.AXValueGetType(value)
        if kind not in (ax.kAXValueCGPointType, ax.kAXValueCGSizeType):
            return None
        good, found = ax.AXValueGetValue(value, kind, None)
        if not good:
            return None
        first, second = found
        return (first, second)

    def node(self, element: Any) -> Node | None:
        import ApplicationServices as ax

        failed, found = ax.AXUIElementCopyMultipleAttributeValues(element, _ASKED, 0, None)
        if failed or found is None:
            return None
        told = dict(zip(_ASKED, map(self._plain, found), strict=True))
        x, y = told["AXPosition"] or (0, 0)
        w, h = told["AXSize"] or (0, 0)
        rect = Rect(round(x), round(y), round(x + w), round(y + h))
        if not told["AXTitle"] and (label := told["AXTitleUIElement"]) is not None:
            told["AXTitleUIElement"] = self.ask(label, "AXValue") or self.ask(label, "AXTitle")
        return Node(told, rect, list(told["AXChildren"] or ()))

    # -- walking through a window --------------------------------------------------
    def window(self, win: WindowInfo) -> Any:
        app = self.app(win.pid)
        for what in ("AXFocusedWindow", "AXMainWindow"):
            found = self.ask(app, what)
            if found is not None and window_id(found) == win.hwnd:
                return found
        for found in self.ask(app, "AXWindows") or ():
            if window_id(found) == win.hwnd:
                return found
        return None

    def _open_up(self, win: WindowInfo, browser: bool) -> None:
        """Browsers and all programs made with Chromium describe their pages only when
        somebody asks for this. They need a moment to do so the first time."""
        if win.pid in self._opened:
            return
        self._opened.add(win.pid)
        app = self.app(win.pid)
        asked = self.set(app, "AXManualAccessibility", True)
        if browser:
            asked = self.set(app, "AXEnhancedUserInterface", True) or asked
        if asked:
            time.sleep(_OPENS_UP_S)

    def _walk(self, top: Any, seen: Rect, deadline: float, into_pages: bool = True) -> Any:
        """Every control in the order of reading, with how deep it is."""
        waiting = [(top, 0)]
        count = 0
        while waiting and count < MAX_NODES:
            if time.monotonic() > deadline:
                return  # what was read so far is better than nothing
            element, deep = waiting.pop()
            count += 1
            node = self.node(element)
            if node is None or (deep and outside(node.rect, seen)):
                continue
            yield node, deep
            if node.role == "AXMenuBarItem" and not node.told.get("AXSelected"):
                continue  # this menu is closed
            if node.role == "AXWebArea" and not into_pages:
                continue
            waiting += [(child, deep + 1) for child in reversed(node.children)]

    @contextlib.contextmanager
    def _reading(self) -> Iterator[None]:
        import objc

        with self._lock, objc.autorelease_pool():
            yield

    def read(self, win: WindowInfo, limit: int, browser: bool, screen: Rect) -> list[UiElement]:
        with self._reading():
            self._open_up(win, browser)
            deadline = time.monotonic() + READ_TIMEOUT_S
            top = self.window(win)
            if top is None:
                return []
            nodes = list(self._walk(top, win.rect, deadline))
            menus = self.ask(self.app(win.pid), "AXMenuBar")
            if menus is not None:  # its menus are at the top of the screen, not in the window
                nodes += self._walk(menus, screen, max(deadline, time.monotonic() + 0.5))
        out: list[UiElement] = []
        for n, (node, deep) in enumerate(nodes):
            words = self._words_in(nodes, n, deep) if node.role in ("AXRow", "AXCell") else ""
            made = element(node, len(out) + 1, words)
            if made is not None:
                out.append(made)
            if len(out) >= limit:
                break
        return out

    @staticmethod
    def _words_in(nodes: list[tuple[Node, int]], n: int, deep: int) -> str:
        words = []
        for node, depth in nodes[n + 1 :]:
            if depth <= deep:
                break
            if node.role in ("AXStaticText", "AXTextField") and not node.secret:
                words.append(node.value or node.name)
        return " ".join(words)

    def text(self, win: WindowInfo, limit: int, browser: bool) -> str:
        with self._reading():
            self._open_up(win, browser)
            top = self.window(win)
            if top is None:
                return ""
            deadline = time.monotonic() + TEXT_TIMEOUT_S
            everything = Rect(-(10**7), -(10**7), 10**7, 10**7)  # also what is scrolled away
            nodes = [n for n, _ in self._walk(top, everything, deadline) if not n.secret]
        boxes = [_tidy(n.value) for n in nodes if ROLES.get(n.role) == "edit"]
        best = max(boxes, key=len, default="")
        if len(best) >= SHORT_TEXT:
            return best[:limit]
        lines = [
            _tidy(n.value) or _clean(n.name)
            for n in nodes
            if ROLES.get(n.role) not in (None, "button", "checkbox", "slider")
        ]
        listed = "\n".join(dict.fromkeys(line for line in lines if line))
        return max(best, listed, key=len)[:limit]

    def page_addresses(self, win: WindowInfo) -> list[str]:
        """Only of the outermost pages: a page can put others, with any address, inside."""
        with self._reading():
            self._open_up(win, True)
            top = self.window(win)
            if top is None:
                return []
            deadline = time.monotonic() + READ_TIMEOUT_S
            walked = self._walk(top, win.rect, deadline, into_pages=False)
            pages = [str(n.told.get("AXURL") or "") for n, _ in walked if n.role == "AXWebArea"]
            finished = time.monotonic() <= deadline
        return pages if finished and len(pages) <= MAX_DOCUMENTS else []
