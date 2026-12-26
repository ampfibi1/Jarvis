"""Reads the controls of a window by name on Linux, the way screen readers do (AT-SPI).

Like `uia` on Windows it only reads: names of buttons, contents of text boxes and the
address of a web page, straight from the program. Clicks go through the mouse.
"""

from __future__ import annotations

import contextlib
import logging
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from jarvis_desktop.tools.desktop import Rect, UiElement, WindowInfo
from jarvis_desktop.tools.uia import MAX_DOCUMENTS, MAX_RAW, SHORT_TEXT, _clean, _tidy

log = logging.getLogger(__name__)

READ_TIMEOUT_S = 3.0
TEXT_TIMEOUT_S = 6.0
MAX_NODES = 4000
_OPENS_UP_S = 0.8
_A11Y = "org.a11y.atspi"
_ROOT = "/org/a11y/atspi/accessible/root"
_PROPERTIES = "org.freedesktop.DBus.Properties"

# AT-SPI role number -> the same short names as on Windows.
ROLES: dict[int, str] = {
    7: "checkbox",
    8: "menuitem",
    11: "combobox",
    29: "text",
    32: "listitem",
    33: "menuitem",
    35: "menuitem",
    37: "tab",
    40: "edit",  # password
    43: "button",
    44: "radio",
    45: "menuitem",
    51: "slider",
    52: "edit",  # a number with arrows
    56: "cell",
    61: "edit",
    62: "button",
    73: "text",
    79: "edit",
    82: "document",
    83: "text",
    88: "link",
    91: "treeitem",
    92: "document",
    93: "document",
    94: "document",
    95: "document",
    96: "document",
    116: "text",
    129: "button",
    130: "checkbox",
}
_PASSWORD, _TERMINAL = 40, 60
_CHECKED, _ENABLED, _PRESSED, _SELECTED, _SENSITIVE, _SHOWING = 4, 8, 20, 23, 24, 25
_ON_SCREEN, _IN_WINDOW = 0, 1

Place = tuple[str, str]  # (name on the bus, object path)


@dataclass
class Node:
    place: Place
    order: tuple[int, ...]  # where it is in the tree: the order of reading
    role: int = 0
    states: int = 0
    name: str = ""
    rect: Rect = field(default_factory=lambda: Rect(0, 0, 0, 0))
    children: list[Place] = field(default_factory=list)
    counts: int = 0  # places from the corner of the screen or of the window

    def has(self, state: int) -> bool:
        return bool(self.states >> state & 1)


@dataclass(frozen=True)
class Places:
    """From the places that a program tells to the pixels of the screen."""

    factor: int = 1  # a program that draws everything twice as large tells half of it
    left: int = 0
    top: int = 0

    def rect(self, told: Rect) -> Rect:
        return Rect(
            told.left * self.factor + self.left,
            told.top * self.factor + self.top,
            told.right * self.factor + self.left,
            told.bottom * self.factor + self.top,
        )


def places(window: Rect, frame: Rect, in_window: bool, shadow: tuple[int, int]) -> Places:
    """``in_window``: the program counts from the corner of its window, without the
    ``shadow`` around it. Others count from the corner of the screen."""
    factor = max(1, round(window.width / frame.width)) if frame.width > 0 else 1
    if not in_window:
        return Places(factor)
    return Places(factor, window.left + shadow[0], window.top + shadow[1])


def element(node: Node, ref: int, value: str, where: Places) -> UiElement | None:
    role = ROLES.get(node.role)
    rect = where.rect(node.rect)
    if role is None or rect.width <= 1 or rect.height <= 1:
        return None
    name = _clean(node.name)
    if node.role == _PASSWORD:
        value = "(password, hidden)"
    if not name and not value and role not in ("edit", "document", "combobox"):
        return None
    state = None
    if role in ("checkbox", "button") and (node.has(_CHECKED) or node.has(_PRESSED)):
        state = "on"
    elif node.has(_SELECTED) or (role in ("radio", "menuitem") and node.has(_CHECKED)):
        state = "selected"
    return UiElement(
        ref=ref,
        role=role,
        name=name,
        value=_clean(value),
        rect=rect,
        enabled=node.has(_ENABLED) or node.has(_SENSITIVE),
        state=state,
    )


class AtspiReader:  # pragma: no cover - needs a real desktop
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._bus: Any = None
        self._opened: set[Place] = set()
        # Width of the shadow that a program draws around its window: left and top.
        self.shadow: Callable[[int], tuple[int, int]] = lambda hwnd: (0, 0)

    # -- the bus -------------------------------------------------------------
    def _connect(self) -> None:
        from jeepney.io.blocking import open_dbus_connection

        with open_dbus_connection("SESSION") as session:
            where = _call("org.a11y.Bus", "/org/a11y/bus", "org.a11y.Bus", "GetAddress")
            address = session.send_and_get_reply(where, timeout=READ_TIMEOUT_S).body[0]
            # Browsers and others only describe their windows when someone reads them.
            ask = _call(
                "org.a11y.Bus",
                "/org/a11y/bus",
                _PROPERTIES,
                "Set",
                "ssv",
                ("org.a11y.Status", "IsEnabled", ("b", True)),
            )
            session.send_and_get_reply(ask, timeout=READ_TIMEOUT_S)
        self._bus = open_dbus_connection(address)

    def wake(self) -> None:
        """Lets programs know early that someone reads: some look only when they start."""
        with contextlib.suppress(Exception), self._lock:
            if self._bus is None:
                self._connect()

    def _ask(self, messages: Sequence[Any], deadline: float) -> list[Any]:
        """All questions at once, then all answers: None for one that failed."""
        from jeepney import MessageType

        waiting: dict[int, int] = {}
        out: list[Any] = [None] * len(messages)
        for start in range(0, len(messages), 200):  # more could fill both ends
            for n, message in enumerate(messages[start : start + 200], start):
                serial = next(self._bus.outgoing_serial)
                waiting[serial] = n
                self._bus.send(message, serial=serial)
            while waiting:
                left = deadline - time.monotonic()
                if left <= 0:
                    raise TimeoutError("the program does not answer")
                reply = self._bus.receive(timeout=left)
                asked = reply.header.fields.get(5)  # reply_serial
                n = waiting.pop(asked, -1) if asked is not None else -1
                if n >= 0 and reply.header.message_type == MessageType.method_return:
                    out[n] = reply.body[0] if reply.body else None
        return out

    def _read(self, work: Any, timeout_s: float) -> Any:
        with self._lock:
            try:
                if self._bus is None:
                    self._connect()
                return work(time.monotonic() + timeout_s)
            except Exception:
                # Late answers must not be taken for answers to the next question.
                bus, self._bus = self._bus, None
                if bus is not None:
                    bus.close()
                raise

    # -- finding the window ----------------------------------------------------
    def _frame(self, win: WindowInfo, deadline: float) -> Node | None:
        registry = (f"{_A11Y}.Registry", _ROOT)
        programs = self._ask([_children(registry)], deadline)[0] or []
        pids = self._ask([_pid(name) for name, _path in programs], deadline)
        own = [tuple(p) for p, pid in zip(programs, pids, strict=True) if pid == win.pid]
        inside = self._ask([_children(p) for p in own], deadline)
        kits = self._ask([_get(p, "Application", "ToolkitName") for p in own], deadline)
        versions = self._ask([_get(p, "Application", "Version") for p in own], deadline)
        nodes = []
        for children, kit, version in zip(inside, kits, versions, strict=True):
            # GTK 4 does not know where on the screen it is, and answers 0, 0.
            gtk = bool(kit and version) and str(kit[1]).lower() == "gtk"
            counts = _IN_WINDOW if gtk and not str(version[1]).startswith("3") else _ON_SCREEN
            nodes += [Node((c[0], c[1]), (), counts=counts) for c in children or []]
        nodes = self._describe(nodes, deadline)
        titled = [n for n in nodes if n.name.strip() == win.title.strip()]
        showing = [n for n in titled or nodes if n.has(_SHOWING)] or titled
        if len(showing) > 1:  # two windows with one title: the one of this size
            size = (win.rect.width, win.rect.height)
            showing.sort(key=lambda n: abs(n.rect.width - size[0]) + abs(n.rect.height - size[1]))
        if not showing:
            return None
        self._open_up(showing[0], deadline)
        return showing[0]

    def _open_up(self, frame: Node, deadline: float) -> None:
        """Chrome and all programs made with it describe their pages only from the moment
        that somebody asks for this. They need a moment to do so the first time."""
        self._ask([_call(*frame.place, f"{_A11Y}.Accessible", "GetAttributes")], deadline)
        if frame.place in self._opened:
            return
        self._opened.add(frame.place)
        kit = self._ask([_get((frame.place[0], _ROOT), "Application", "ToolkitName")], deadline)
        if kit[0] and str(kit[0][1]) == "Chromium":
            time.sleep(_OPENS_UP_S)
            self._describe([frame], deadline)

    def _describe(self, nodes: list[Node], deadline: float) -> list[Node]:
        questions = [
            q
            for n in nodes
            for q in (
                _call(*n.place, f"{_A11Y}.Accessible", "GetRole"),
                _call(*n.place, f"{_A11Y}.Accessible", "GetState"),
                _get(n.place, "Accessible", "Name"),
                _call(*n.place, f"{_A11Y}.Component", "GetExtents", "u", (n.counts,)),
                _children(n.place),
            )
        ]
        answers = self._ask(questions, deadline)
        for i, node in enumerate(nodes):
            role, states, name, extents, children = answers[i * 5 : i * 5 + 5]
            node.role = role or 0
            node.states = sum(part << 32 * at for at, part in enumerate(states or []))
            node.name = str(name[1]) if name else ""
            if extents:
                x, y, width, height = extents
                node.rect = Rect(x, y, x + width, y + height)
            node.children = [(c[0], c[1]) for c in children or []]
        return nodes

    def _walk(self, frame: Node, deadline: float, into_documents: bool = True) -> list[Node]:
        """Everything that shows, in the order of reading."""
        out: list[Node] = []
        level = [frame]
        while level and len(out) < MAX_NODES:
            following = [
                Node(place, (*node.order, n), counts=node.counts)
                for node in level
                if into_documents or ROLES.get(node.role) != "document"
                for n, place in enumerate(node.children)
            ]
            found = self._describe(following[: MAX_NODES - len(out)], deadline)
            level = [n for n in found if n.has(_SHOWING)]
            out += level
        return sorted(out, key=lambda n: n.order)

    def _texts(self, nodes: Sequence[Node], limit: int, deadline: float) -> list[str]:
        # Qt gives nothing at all when it is asked for more than there is.
        counts = self._ask([_get(n.place, "Text", "CharacterCount") for n in nodes], deadline)
        ends = [min(int(c[1]), limit) if c else 0 for c in counts]
        asked = [
            _call(*n.place, f"{_A11Y}.Text", "GetText", "ii", (0, end))
            for n, end in zip(nodes, ends, strict=True)
        ]
        # An object inside the text (a picture, a link) leaves a U+FFFC behind.
        return [str(t or "").replace("\ufffc", " ") for t in self._ask(asked, deadline)]

    # -- what JARVIS asks for --------------------------------------------------
    def read(self, win: WindowInfo, limit: int) -> list[UiElement]:
        found: list[UiElement] = self._read(lambda d: self._elements(win, limit, d), READ_TIMEOUT_S)
        return found

    def _elements(self, win: WindowInfo, limit: int, deadline: float) -> list[UiElement]:
        frame = self._frame(win, deadline)
        if frame is None:
            return []
        nodes = [n for n in self._walk(frame, deadline) if n.role in ROLES]
        boxes = [n for n in nodes if ROLES[n.role] == "edit" and n.role != _PASSWORD]
        values = {
            n.place: text for n, text in zip(boxes, self._texts(boxes, 400, deadline), strict=True)
        }
        sliders = [n for n in nodes if ROLES[n.role] == "slider"]
        numbers = self._ask([_get(n.place, "Value", "CurrentValue") for n in sliders], deadline)
        for node, number in zip(sliders, numbers, strict=True):
            values[node.place] = f"{number[1]:g}" if number else ""
        where = places(win.rect, frame.rect, frame.counts == _IN_WINDOW, self.shadow(win.hwnd))
        out: list[UiElement] = []
        for node in nodes:
            made = element(node, len(out) + 1, values.get(node.place, ""), where)
            if made is not None:
                out.append(made)
            if len(out) >= limit:
                break
        return out

    def text(self, win: WindowInfo, limit: int) -> str:
        found: str = self._read(lambda d: self._text(win, limit, d), TEXT_TIMEOUT_S)
        return found

    def _text(self, win: WindowInfo, limit: int, deadline: float) -> str:
        frame = self._frame(win, deadline)
        if frame is None:
            return ""
        nodes = [n for n in self._walk(frame, deadline) if n.role != _PASSWORD]
        boxes = [n for n in nodes if ROLES.get(n.role) == "edit" or n.role == _TERMINAL]
        texts = self._texts(boxes[:MAX_DOCUMENTS], MAX_RAW, deadline)
        best = max(map(_tidy, texts), key=len, default="")
        if len(best) >= SHORT_TEXT:
            return best[:limit]
        # A page is many small pieces: each one says its own words.
        pieces = [n for n in nodes if ROLES.get(n.role) not in (None, "button")]
        words = self._texts(pieces, 4000, deadline)
        lines = [_tidy(w) or _clean(n.name) for n, w in zip(pieces, words, strict=True)]
        listed = "\n".join(dict.fromkeys(line for line in lines if line))
        return max(best, listed, key=len)[:limit]

    def page_addresses(self, win: WindowInfo) -> list[str]:
        """Only of the outermost pages: a page can put others, with any address, inside."""
        found: list[str] = self._read(lambda d: self._addresses(win, d), READ_TIMEOUT_S)
        return found

    def _addresses(self, win: WindowInfo, deadline: float) -> list[str]:
        frame = self._frame(win, deadline)
        if frame is None:
            return []
        walked = self._walk(frame, deadline, into_documents=False)
        pages = [n for n in walked if ROLES.get(n.role) == "document"]
        if len(pages) > MAX_DOCUMENTS:
            return []
        interface = f"{_A11Y}.Document"
        # Firefox calls it DocURL, Chrome URI.
        asked = [
            _call(*n.place, interface, "GetAttributeValue", "s", (name,))
            for n in pages
            for name in ("DocURL", "URI")
        ]
        told = [str(a or "") for a in self._ask(asked, deadline)]
        return [a or b for a, b in zip(told[::2], told[1::2], strict=True)]


def _call(
    name: str, path: str, interface: str, method: str, signature: str = "", body: Any = ()
) -> Any:
    from jeepney import DBusAddress, new_method_call

    address = DBusAddress(path, bus_name=name, interface=interface)
    return new_method_call(address, method, signature or None, body)


def _get(place: Place, interface: str, name: str) -> Any:
    return _call(*place, _PROPERTIES, "Get", "ss", (f"{_A11Y}.{interface}", name))


def _children(place: Any) -> Any:
    return _call(place[0], place[1], f"{_A11Y}.Accessible", "GetChildren")


def _pid(name: str) -> Any:
    bus = "org.freedesktop.DBus"
    return _call(bus, "/org/freedesktop/DBus", bus, "GetConnectionUnixProcessID", "s", (name,))
