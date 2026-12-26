"""The look of the JARVIS window: colours, letters and the parts it is built from.

The values are those of the phone app (apps/mobile/src/ui/theme.ts). Tk has only square
controls, so the round ones are small pictures, drawn here once at the size of this screen,
that ttk stretches between their corners. Everything stays a normal ttk widget: Tab, Space
and screen magnifiers work as in any program.
"""

from __future__ import annotations

import base64
import contextlib
import io
import math
import re
import sys
import threading
import tkinter as tk
from collections import deque
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path
from tkinter import font as tkfont
from tkinter import ttk
from typing import Any, Literal

from PIL import Image, ImageDraw

from jarvis_desktop.languages import right_to_left, tr

CHROME = "#070809"  # the frame around the page: title bar and menu
BG = "#0c0d0f"
CARD = "#131417"
CARD_HI = "#1c1d21"
HOVER = "#25272c"
BORDER = "#26272a"  # 9 % of the words' colour on a card; Tk has no see-through lines
BORDER_HI = "#3a3b3f"
TEXT = "#ecedf0"
SECONDARY = "#aaadb5"
MUTED = "#8b8f98"
PRIMARY = "#ecedf0"
PRIMARY_HOVER = "#ffffff"
ON_PRIMARY = "#0e0f11"
ACCENT = "#62d2e8"  # water: links, focus, "on"
GREEN = "#4cc38a"
AMBER = "#e8b45a"
RED = "#d9363e"
RED_HOVER = "#c22b33"
RED_SOFT = "#2f191c"
RED_TEXT = "#ff9092"  # red words; the button red is too dark to read

ASSETS = Path(__file__).with_name("assets")

Font = tuple[str, int]


class _Look:
    """What depends on this computer. Set once by setup()."""

    scale = 1.0
    sans = "Segoe UI"
    medium = "Segoe UI Semibold"
    own = (sans, medium)  # for a window that reads from the left
    mono = "Consolas"


_pictures: dict[object, tk.PhotoImage] = {}  # Tk forgets a picture nobody holds


def px(n: float) -> int:
    """A length on a normal screen, in the pixels of this one."""
    return round(n * _Look.scale)


def _points(size: int) -> int:
    """A Mac counts 72 of them to an inch of its screen, the others 96."""
    return round(size * 4 / 3) if sys.platform == "darwin" else size


def font(size: int = 10, medium: bool = False) -> Font:
    return (_Look.medium if medium else _Look.sans, _points(size))


def mono(size: int = 10) -> Font:
    return (_Look.mono, _points(size))


# Python deletes what nobody holds any more in whichever thread is running. For these, Tk
# makes any thread but its own wait until the window has time: JARVIS stood still for
# seconds, and forever if the window was waiting for that thread. So they are kept until
# the window's own thread comes by.
_left: deque[Callable[[], None]] = deque()


def _delete_here(kind: Any) -> None:
    delete = kind.__del__
    if getattr(delete, "kept_apart", False):
        return

    def __del__(self: Any) -> None:
        if threading.current_thread() is threading.main_thread():
            delete(self)
        else:
            _left.append(lambda: delete(self))

    __del__.kept_apart = True  # type: ignore[attr-defined]
    kind.__del__ = __del__


def tidy_up() -> None:
    """Delete what other threads left. Only in the window's own thread."""
    while _left:
        with contextlib.suppress(tk.TclError, RuntimeError):  # the window is gone already
            _left.popleft()()


def _load_fonts(root: tk.Misc) -> None:
    """Geist for this program only; nothing is installed. One of the system where that fails."""
    import ctypes

    files = [ASSETS / f"{n}.ttf" for n in ("Geist-Regular", "Geist-Medium", "GeistMono-Regular")]
    if sys.platform == "win32":
        add = ctypes.WinDLL("gdi32").AddFontResourceExW
        for file in files:
            add(str(file), 0x10, None)  # FR_PRIVATE
    elif sys.platform == "darwin":
        _Look.own, _Look.mono = ("Helvetica Neue", "Helvetica Neue"), "Menlo"
        if _fonts_of_mac(files):  # the list of families, below, learns of them only later
            _Look.own, _Look.mono = ("Geist", "Geist Medium"), "Geist Mono"
    else:
        _Look.own, _Look.mono = ("Noto Sans", "Noto Sans"), "Noto Sans Mono"
        with contextlib.suppress(OSError, AttributeError):
            fonts = ctypes.CDLL("libfontconfig.so.1")  # Tk finds its fonts with it too
            for file in files:
                fonts.FcConfigAppFontAddFile(None, str(file).encode())
    known = set(root.tk.splitlist(root.tk.call("font", "families")))
    # On Linux Tk lists a font by one of its names only, and takes it by all of them.
    if "Geist" in known and (sys.platform != "win32" or "Geist Medium" in known):
        _Look.own = ("Geist", "Geist Medium")  # a Mac finds the second by its full name
    if "Geist Mono" in known:
        _Look.mono = "Geist Mono"


def _fonts_of_mac(files: list[Path]) -> bool:  # pragma: no cover - Mac only
    from CoreText import CTFontManagerRegisterFontsForURL
    from Foundation import NSURL

    this_program = 1
    done = [
        CTFontManagerRegisterFontsForURL(NSURL.fileURLWithPath_(str(file)), this_program, None)
        for file in files
    ]
    return all(ok for ok, _problem in done)


# --- pictures ---------------------------------------------------------------------
_FINE = 4  # drawn this many times larger, then shrunk, for smooth edges


def photo(root: tk.Misc, draw: Callable[..., Image.Image], *how: Any) -> tk.PhotoImage:
    """The picture ``draw(*how)`` for Tk; the same one is made only once."""
    key = (draw.__name__, how)
    if key not in _pictures:
        data = io.BytesIO()
        draw(*how).save(data, "PNG")
        _pictures[key] = tk.PhotoImage(master=root, data=base64.b64encode(data.getvalue()))
    return _pictures[key]


def rounded(
    size: int, radius: float, fill: str | None, line: str | None = None, on: str | None = None
) -> Image.Image:
    """A round-cornered square with a thin line.

    ``on`` is the colour it lies on. Tk draws a picture without see-through parts far faster.
    """
    big = size * _FINE
    image = Image.new("RGB", (big, big), on) if on else Image.new("RGBA", (big, big))
    ImageDraw.Draw(image).rounded_rectangle(
        (0, 0, big - 1, big - 1),
        radius * _FINE,
        fill=fill,
        outline=line,
        width=max(1, px(1)) * _FINE if line else 0,
    )
    return image.resize((size, size), Image.Resampling.LANCZOS)


# On a 24 x 24 grid, like the app's icons.
_LINES: dict[str, tuple[tuple[tuple[float, float], ...], ...]] = {
    "check": (((5, 12.5), (10, 17.5), (19, 7)),),
    "back": (((15, 6), (9, 12), (15, 18)),),
    "forward": (((9, 6), (15, 12), (9, 18)),),
    "down": (((6, 9), (12, 15), (18, 9)),),
    "home": (((4, 11), (12, 4), (20, 11)), ((6, 9.5), (6, 20), (18, 20), (18, 9.5))),
    "devices": (
        ((7, 3), (17, 3), (17, 21), (7, 21), (7, 3)),
        ((11, 17.5), (13, 17.5)),
    ),
    "ai": (
        (
            *((9.5, 5), (10.5, 3.4), (13.5, 3.4), (14.5, 5), (14.5, 11)),
            *((13.5, 12.8), (10.5, 12.8), (9.5, 11), (9.5, 5)),
        ),
        ((5.5, 10.5), (6.5, 14), (9, 16.2), (12, 17), (15, 16.2), (17.5, 14), (18.5, 10.5)),
        ((12, 17), (12, 21)),
    ),
    "settings": (
        ((4, 7), (20, 7)),
        ((4, 12), (20, 12)),
        ((4, 17), (20, 17)),
        ((9, 5), (9, 9)),
        ((15, 10), (15, 14)),
        ((8, 15), (8, 19)),
    ),
}


def icon(name: str, colour: str, size: int = 16) -> Image.Image:
    side = px(size) * _FINE
    unit, width = side / 24, round(side / 24 * 1.9)
    image = Image.new("RGBA", (side, side))
    pen = ImageDraw.Draw(image)
    for line in _LINES[name]:
        points = [(x * unit, y * unit) for x, y in line]
        pen.line(points, fill=colour, width=width, joint="curve")
        for x, y in (points[0], points[-1]):
            r = width / 2
            pen.ellipse((x - r, y - r, x + r, y + r), fill=colour)
    return image.resize((side // _FINE, side // _FINE), Image.Resampling.LANCZOS)


def dot(colour: str, size: int = 8) -> Image.Image:
    return rounded(px(size), px(size) / 2, colour)


def mark(size: int, colour: str = TEXT) -> Image.Image:
    """The logo, small and flat: a ring with the character ~ twice (Mark in Icon.tsx)."""
    side = px(size) * _FINE
    unit = side / 24
    image = Image.new("RGBA", (side, side))
    pen = ImageDraw.Draw(image)
    pen.ellipse(
        (2 * unit, 2 * unit, 22 * unit, 22 * unit), outline=colour, width=round(1.75 * unit)
    )
    for middle, half, y, high in ((12, 5.6, 12.2, 1.6), (12, 3.8, 16.4, 1.1)):
        for i in range(97):  # a round pen along the wave
            a = i / 48 - 1
            x, at = middle + a * half, y + high * math.sin(a * math.pi)
            box = (x - 1, at - 1, x + 1, at + 1)
            pen.ellipse([v * unit for v in box], fill=ACCENT)
    return image.resize((side // _FINE, side // _FINE), Image.Resampling.LANCZOS)


def _switch(on: bool, line: str | None = None) -> Image.Image:
    w, h, gap = px(36) * _FINE, px(20) * _FINE, px(3) * _FINE
    image = Image.new("RGBA", (w, h))
    pen = ImageDraw.Draw(image)
    track = ACCENT if on else HOVER
    pen.rounded_rectangle(
        (0, 0, w - 1, h - 1), h / 2, fill=track, outline=line, width=px(2) * _FINE
    )
    left = w - h + gap if on else gap
    pen.ellipse((left, gap, left + h - 2 * gap, h - gap - 1), fill=ON_PRIMARY if on else SECONDARY)
    return image.resize((w // _FINE, h // _FINE), Image.Resampling.LANCZOS)


# --- the style --------------------------------------------------------------------
def setup(root: tk.Tk) -> ttk.Style:
    _Look.scale = max(1.0, round(root.winfo_fpixels("1i") / 96, 2))
    _load_fonts(root)
    for kind in (tk.Variable, tk.Image, tkfont.Font):
        _delete_here(kind)

    def tidy() -> None:
        tidy_up()
        root.after(1000, tidy)

    tidy()
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", background=BG, foreground=TEXT, borderwidth=0)

    def body(
        name: str,
        radius: float,
        normal: tuple[str | None, str | None],
        *states: Any,
        on: str = CARD,
        size: int = 120,
    ) -> None:
        """A round element; ``states`` are (state, fill, line), the first that fits wins.

        Tk fills a wide element by repeating the middle of the picture, which is slow with
        many small pieces, so ``size`` should be near that of the element.
        """

        def draw(fill: str | None, line: str | None) -> tk.PhotoImage:
            return photo(root, rounded, px(size), px(radius), fill, line, on)

        edge = px(radius) + (px(2) if radius > 3 else 0)
        # Fewer words for the type checker than the stubs have for this Tk call.
        create: Any = style.element_create
        create(
            name,
            "image",
            draw(*normal),
            *((*state, draw(fill, line)) for *state, fill, line in states),
            border=edge,
            width=2 * edge,
            height=2 * edge,
            padding=0,
            sticky="nsew",
        )

    def layers(outer: str, *inner: str) -> list[Any]:
        """The layout that puts each element inside the one before it."""
        tree: list[Any] = []
        for name in reversed((outer, *inner)):
            options: dict[str, Any] = {"sticky": "nswe"}
            if tree:
                options["children"] = tree
            tree = [(name, options)]
        return tree

    # Panels: a card on the page, and what lies on it.
    body("Panel.body", 14, (CARD, BORDER), on=BG, size=440)
    style.layout("Panel.TFrame", layers("Panel.body"))
    style.configure("Panel.TFrame", background=BG)
    # The page is a sheet that lies on the darker frame, next to the menu.
    body("Sheet.body", 12, (BG, BORDER), on=CHROME, size=440)
    style.layout("Sheet.TFrame", layers("Sheet.body"))
    style.configure("Sheet.TFrame", background=CHROME)
    style.configure("Side.TFrame", background=CHROME)
    body("Tile.body", 12, ("#ffffff", None), size=240)
    style.layout("Tile.TFrame", layers("Tile.body"))
    style.configure("Tile.TFrame", background=CARD)
    style.configure("Card.TFrame", background=CARD)
    style.configure("Line.TFrame", background=BORDER)

    for name, back in (("", BG), ("Card.", CARD), ("Side.", CHROME)):
        for role, colour in (
            *(("", TEXT), ("Name.", TEXT), ("Head.", TEXT), ("Title.", TEXT)),
            *(("Text.", SECONDARY), ("Muted.", MUTED)),
        ):
            style.configure(f"{name}{role}TLabel", background=back, foreground=colour)
        style.configure(f"{name}Mono.TLabel", background=back, foreground=SECONDARY, font=mono(9))
    body("Key.body", 5, (CARD_HI, BORDER_HI), on=CHROME)
    style.layout("Key.TLabel", layers("Key.body", "Label.padding", "Label.label"))
    style.configure("Key.TLabel", background=CHROME, foreground=SECONDARY, padding=(px(6), px(2)))
    body("Card.Key.body", 5, (CARD_HI, BORDER_HI))
    style.layout("Card.Key.TLabel", layers("Card.Key.body", "Label.padding", "Label.label"))
    style.configure("Card.Key.TLabel", background=CARD, foreground=MUTED, padding=(px(6), px(2)))

    # Buttons. The name says what for, the page they lie on is a card.
    for name, fill, line, hover, ink in (  # STOP lies on the frame, the others on cards
        ("", CARD_HI, BORDER, HOVER, TEXT),
        ("Primary.", PRIMARY, None, PRIMARY_HOVER, ON_PRIMARY),
        ("Stop.", RED, None, RED_HOVER, "#ffffff"),
        ("Danger.", CARD_HI, BORDER, RED_SOFT, RED_TEXT),
        ("Ghost.", CARD, None, CARD_HI, SECONDARY),
    ):
        ground = CHROME if name == "Stop." else CARD
        body(
            f"{name}Button.body",
            9,
            (fill, line),
            ("disabled", CARD_HI, None),
            ("pressed", fill, line),
            ("focus", hover, ACCENT),
            ("active", hover, line),
            on=ground,
        )
        style.layout(
            f"{name}TButton", layers(f"{name}Button.body", "Button.padding", "Button.label")
        )
        style.configure(
            f"{name}TButton",
            background=ground,
            foreground=ink,
            padding=(px(14), px(8)),
            anchor="center",
        )
        style.map(
            f"{name}TButton",
            foreground=[("disabled", MUTED), ("active", TEXT if name == "Ghost." else ink)],
            background=[("active", ground)],
        )
    style.configure("Ghost.TButton", width=0)  # as wide as its words
    # On the page itself, not on a card.
    body(
        "Page.Button.body",
        9,
        (BG, None),
        ("focus", CARD_HI, ACCENT),
        ("active", CARD_HI, None),
        on=BG,
    )
    style.layout("Page.TButton", layers("Page.Button.body", "Button.padding", "Button.label"))
    style.configure(
        "Page.TButton",
        background=BG,
        foreground=SECONDARY,
        padding=(px(8), px(6)),
        width=0,
    )
    style.map("Page.TButton", foreground=[("active", TEXT)], background=[("active", BG)])

    # The menu: one line is chosen.
    body(
        "Nav.body",
        8,
        (CHROME, None),
        ("selected", "focus", CARD_HI, ACCENT),
        ("selected", CARD_HI, None),
        ("focus", CHROME, ACCENT),
        ("active", CARD, None),
        on=CHROME,
    )
    style.layout("Nav.TRadiobutton", layers("Nav.body", "Nav.padding", "Radiobutton.label"))
    style.configure(
        "Nav.TRadiobutton",
        background=CHROME,
        foreground=SECONDARY,
        padding=(px(12), px(8)),
        space=px(12),
    )
    style.map(
        "Nav.TRadiobutton",
        foreground=[("selected", TEXT), ("active", TEXT)],
        background=[("active", CHROME)],
    )

    # Fields.
    body("Field.body", 9, (BG, BORDER_HI), ("focus", BG, ACCENT))
    style.layout("TEntry", layers("Field.body", "Entry.padding", "Entry.textarea"))
    style.configure(
        "TEntry",
        background=CARD,
        foreground=TEXT,
        insertcolor=TEXT,
        selectbackground=BORDER_HI,
        selectforeground=TEXT,
        padding=(px(10), px(9)),
    )
    picture: Any = style.element_create
    picture("Field.arrow", "image", photo(root, icon, "down", SECONDARY), sticky="")
    style.layout(
        "TCombobox",
        [
            (
                "Field.body",
                {
                    "sticky": "nswe",
                    "children": [
                        (
                            "Combobox.padding",
                            {
                                "sticky": "nswe",
                                "children": [
                                    ("Field.arrow", {"side": "right", "sticky": ""}),
                                    ("Combobox.textarea", {"sticky": "nswe"}),
                                ],
                            },
                        )
                    ],
                },
            )
        ],
    )
    style.configure("TCombobox", background=CARD, foreground=TEXT, padding=(px(10), px(9)))
    root.unbind_class("TCombobox", "<MouseWheel>")  # scrolling the page must not choose
    style.map(
        "TCombobox",
        foreground=[("disabled", MUTED)],
        selectbackground=[("readonly", BG)],
        selectforeground=[("readonly", TEXT)],
    )
    for part, colour in (
        ("background", CARD_HI),
        ("foreground", TEXT),
        ("selectBackground", HOVER),
        ("selectForeground", TEXT),
    ):
        root.option_add(f"*TCombobox*Listbox.{part}", colour)
    root.option_add("*TCombobox*Listbox.borderWidth", px(8))  # room around the names
    root.option_add("*TCombobox*Listbox.relief", "flat")
    root.option_add("*TCombobox*Listbox.highlightThickness", 0)
    style.configure("TCombobox", postoffset=(0, px(4), 0, 0))
    style.configure("ComboboxPopdownFrame", background=CARD_HI, relief="flat")

    picture(
        "Switch.body",
        "image",
        photo(root, _switch, False),
        ("selected", "focus", photo(root, _switch, True, TEXT)),
        ("selected", photo(root, _switch, True)),
        ("focus", photo(root, _switch, False, ACCENT)),
        sticky="",
    )
    body("Bar.thumb", 3, (BORDER_HI, None), ("active", MUTED, None), on=BG, size=60)
    style.layout("Slim.Vertical.TScrollbar", [("Bar.thumb", {"sticky": "ns"})])
    style.layout("Switch.TCheckbutton", [("Switch.body", {"sticky": ""})])
    style.configure("Switch.TCheckbutton", background=CARD)
    style.map("Switch.TCheckbutton", background=[("active", CARD)])
    letters(root)
    return style


def letters(root: tk.Misc) -> None:
    """The letters of every style, for the language the window is in now."""
    _Look.sans, _Look.medium = _WITH_ARABIC if right_to_left() else _Look.own
    style = ttk.Style(root)
    style.configure(".", font=font())
    for place in ("", "Card.", "Side."):
        for kind, size, medium in (
            *(("", 10, False), ("Text.", 10, False), ("Muted.", 9, False)),
            *(("Name.", 10, True), ("Head.", 14, True), ("Title.", 19, True)),
        ):
            style.configure(f"{place}{kind}TLabel", font=font(size, medium))
    for name in ("Key.TLabel", "Card.Key.TLabel"):
        style.configure(name, font=font(8))
    for name in ("", "Primary.", "Stop.", "Danger.", "Ghost.", "Page."):
        style.configure(f"{name}TButton", font=font(10, True))
    style.configure("Nav.TRadiobutton", font=font(10, True))
    root.option_add("*TCombobox*Listbox.font", font())


# --- right to left ----------------------------------------------------------------
# The code says left and right as for English. For Arabic every ``pack`` swaps them.
_pack = tk.Pack.pack_configure
_OTHER = {"left": "right", "right": "left", "w": "e", "e": "w", "nw": "ne", "sw": "se"}


def mirrored(options: dict[str, Any]) -> dict[str, Any]:
    turned = dict(options)
    for name in ("side", "anchor"):
        if name in turned:
            turned[name] = _OTHER.get(turned[name], turned[name])
    if isinstance(turned.get("padx"), tuple):
        turned["padx"] = turned["padx"][::-1]
    return turned


def _pack_for_language(self: Any, cnf: Any = {}, **options: Any) -> None:  # noqa: B006
    if right_to_left() and not getattr(self.master, "keeps_order", False):
        cnf, options = mirrored(dict(cnf)), mirrored(options)
    _pack(self, cnf, **options)


for _name in ("pack", "pack_configure"):
    setattr(tk.Pack, _name, _pack_for_language)


def keep_order(row: Any) -> None:
    """What is in here goes from left to right in every language, like Ctrl + Alt + J."""
    row.keeps_order = True


def start() -> Literal["left", "right"]:
    """Where a line begins."""
    return "right" if right_to_left() else "left"


def back() -> str:
    return "forward" if right_to_left() else "back"


# Tk knows no reading direction. It draws a letter that the font lacks in another font, and
# such pieces from left to right, so an Arabic sentence came out word by word in the wrong
# order. Therefore text with Arabic letters gets a font that has them all, and this mark in
# front of every line: "read from the right".
_FROM_RIGHT = "\u202b"
_PIECE = 190  # Tk cuts a line after 200 bytes, and draws the two parts from left to right
_WITH_ARABIC = (
    ("Segoe UI", "Segoe UI Semibold")
    if sys.platform == "win32"
    else ("Geeza Pro", "Geeza Pro")
    if sys.platform == "darwin"
    else ("Noto Sans Arabic", "Noto Sans Arabic Medium")
)
_ARABIC = re.compile("[\u0590-\u08ff\ufb1d-\ufefc]")  # and Hebrew


def lines_from_right(text: str, room: int, measure: Callable[[str], int]) -> str:
    """The text with a mark in front of each line. ``room`` is the longest, 0 for any."""
    lines = []
    for part in text.split("\n"):
        line = ""
        for word in part.split(" "):
            longer = f"{line} {word}" if line else word
            too_long = len(longer.encode()) > _PIECE or bool(room and measure(longer) > room)
            if line and too_long:
                lines.append(line)
                line = word
            else:
                line = longer
        lines.append(line)
    return "\n".join(_FROM_RIGHT + line for line in lines)


_Label: Any = ttk.Label
_label_init, _label_configure = _Label.__init__, _Label.configure


def _readable(self: Any, options: dict[str, Any]) -> dict[str, Any]:
    if not {"text", "wraplength", "font"} & options.keys():
        return options
    self.said = str(options.get("text", self.said))
    self.room = int(options.get("wraplength", self.room))
    self.look = options.get("font", self.look)
    if not _ARABIC.search(self.said):
        return {**options, "text": self.said, "wraplength": self.room, "font": self.look}
    look = self.look or ttk.Style(self).lookup(self.kind, "font")
    family, size, *more = self.tk.splitlist(look)
    family = _WITH_ARABIC[family == _Look.medium or family == _WITH_ARABIC[1]]
    letters = (family, int(size), *more)
    measure = tkfont.Font(self, letters).measure if self.room else len
    text = lines_from_right(self.said, self.room, measure)
    return {**options, "text": text, "wraplength": 0, "font": letters}


def _new_label(self: Any, master: Any = None, **options: Any) -> None:
    self.said, self.room, self.look = "", 0, ""
    self.kind = options.get("style") or "TLabel"
    first = {name: options.pop(name) for name in ("text", "wraplength", "font") if name in options}
    _label_init(self, master, **options)
    if first:
        _change_label(self, **first)


def _change_label(self: Any, cnf: Any = None, **options: Any) -> Any:
    if isinstance(cnf, str) or not (cnf or options):
        return _label_configure(self, cnf)
    return _label_configure(self, **_readable(self, {**(cnf or {}), **options}))


_Label.__init__ = _new_label
_Label.configure = _Label.config = _change_label


# --- parts ------------------------------------------------------------------------
class Words(ttk.Label):
    """A label whose lines break where its own width ends."""

    room: int

    def __init__(self, parent: tk.Misc, text: str = "", style: str = "Card.Text.TLabel") -> None:
        anchor: Literal["e", "w"] = "e" if right_to_left() else "w"
        super().__init__(parent, text=text, style=style, justify=start(), anchor=anchor)
        self.bind("<Configure>", self._wrap)

    def _wrap(self, event: Any) -> None:
        if event.width > 1 and self.room != event.width:
            self.config(wraplength=event.width)


def shorten(text: str, room: int, measure: Callable[[str], int]) -> str:
    """As much of the text as fits, with an ellipsis where it was cut."""
    if measure(text) <= room:
        return text
    low, high = 0, len(text)
    while low < high:
        middle = (low + high + 1) // 2
        if measure(f"{text[:middle].rstrip()}…") <= room:
            low = middle
        else:
            high = middle - 1
    return f"{text[:low].rstrip()}…"


class Panel(ttk.Frame):
    """A card across the page. Things go into ``self``."""

    def __init__(self, parent: tk.Misc, *, padding: int = 20, gap: int = 24) -> None:
        self.outer = ttk.Frame(parent, style="Panel.TFrame", padding=px(1))
        self.outer.pack(fill="x", pady=(0, px(gap)))
        super().__init__(self.outer, style="Card.TFrame")
        self.pack(fill="both", expand=True, padx=px(padding), pady=px(padding))


class Rows(Panel):
    """A card of lines, one below the other, with a hairline between them."""

    def __init__(self, parent: tk.Misc, gap: int = 24) -> None:
        super().__init__(parent, padding=0, gap=gap)
        self.pack_configure(padx=px(20), pady=px(4))
        self._any = False
        self.text: Words | None = None  # of the last line, for one that changes

    def row(self, title: str, text: str = "", mark: str = "") -> ttk.Frame:
        """A line with a name and what to know about it; returns the place for its buttons."""
        if self._any:
            ttk.Frame(self, style="Line.TFrame", height=max(1, px(1))).pack(fill="x")
        self._any = True
        line = ttk.Frame(self, style="Card.TFrame")
        line.pack(fill="x", pady=px(12))
        side = ttk.Frame(line, style="Card.TFrame")
        side.pack(side="right", padx=(px(16), 0))
        words = ttk.Frame(line, style="Card.TFrame")
        words.pack(side="left", fill="x", expand=True)
        head = ttk.Frame(words, style="Card.TFrame")
        head.pack(fill="x")
        name = ttk.Label(head, text=title, style="Card.Name.TLabel")
        name.pack(side="left")
        letters = tkfont.Font(self, ttk.Style(self).lookup("Card.Name.TLabel", "font"))

        def fit(event: Any) -> None:
            others = sum(w.winfo_reqwidth() + px(12) for w in head.winfo_children()[1:])
            name.config(text=shorten(title, event.width - others, letters.measure))

        head.bind("<Configure>", fit)
        if mark:
            ttk.Label(head, image=photo(self, icon, "check", GREEN, 14), style="Card.TLabel").pack(
                side="left", padx=(px(8), px(4))
            )
            ttk.Label(head, text=mark, style="Card.Muted.TLabel", foreground=GREEN).pack(
                side="left"
            )
        if text:
            self.text = Words(words, text, "Card.Muted.TLabel")
            self.text.pack(fill="x", pady=(px(2), 0))
        return side


def link(parent: tk.Misc, text: str, command: Callable[..., object]) -> ttk.Label:
    label = ttk.Label(
        parent, text=text, style="Card.TLabel", foreground=ACCENT, cursor="hand2", takefocus=True
    )
    thin, under = font(), (*font(), "underline")
    label.bind("<Button-1>", command)
    label.bind("<Return>", command)
    for event in ("<Enter>", "<FocusIn>"):
        label.bind(event, lambda _e: label.config(font=under))
    for event in ("<Leave>", "<FocusOut>"):
        label.bind(event, lambda _e: label.config(font=thin))
    return label


def button(
    parent: tk.Misc, text: str, command: Callable[[], object], style: str = "", **more: Any
) -> ttk.Button:
    name = f"{style}.TButton" if style else "TButton"
    if _ARABIC.search(text):
        text = _FROM_RIGHT + text
    return ttk.Button(parent, text=text, command=command, style=name, cursor="hand2", **more)


def _list_of(box: ttk.Combobox) -> Any:
    """The window with the names. Tk makes it when it is first asked for."""
    return box.tk.call("ttk::combobox::PopdownWindow", box)


def choice(
    parent: tk.Misc, names: Sequence[str], chosen: int, command: Callable[[int], object]
) -> ttk.Combobox:
    """One of a few. ``command`` gets the number of the new one."""
    box = ttk.Combobox(parent, state="readonly", values=list(names), width=12, font=font())
    box.current(chosen)

    def picked(_event: Any) -> None:
        box.selection_clear()
        n = box.current()
        box.after_idle(lambda: command(n))  # it may throw this box away

    def round_list() -> None:
        with contextlib.suppress(tk.TclError):  # closed again already
            looks = {_CORNERS: _ROUND_SMALL, _LINE: _for_windows(BORDER_HI)}
            _frame(str(box.tk.call("wm", "frame", _list_of(box))), looks)

    box.bind("<<ComboboxSelected>>", picked)
    # Only once it is on the screen: Tk makes a new frame for it just before.
    shown = box.register(round_list)
    box.configure(postcommand=lambda: box.tk.call("bind", _list_of(box), "<Map>", shown))
    return box


class Scroller(ttk.Frame):
    """A page that scrolls with the wheel when it is higher than the window."""

    def __init__(self, parent: tk.Misc, widest: int = 840) -> None:
        self.widest = widest  # longer lines are hard to read
        self.centred = False  # a page of its own stands in the middle
        self._view = tk.Canvas(parent, bg=BG, highlightthickness=0, bd=0)
        self._view.pack(fill="both", expand=True)
        super().__init__(self._view)
        self._item = self._view.create_window(0, 0, anchor="nw", window=self)
        self._bar = ttk.Scrollbar(
            parent, style="Slim.Vertical.TScrollbar", command=self._view.yview, takefocus=False
        )
        self._view.configure(yscrollcommand=self._bar.set)
        self.bind("<Configure>", lambda _e: self._fit())
        self._view.bind("<Configure>", lambda _e: self._fit())
        window = self.winfo_toplevel()
        window.bind("<MouseWheel>", self._wheel, add="+")
        window.bind("<FocusIn>", self._show, add="+")

    def _fit(self) -> None:
        room, height = self._view.winfo_width(), self.winfo_reqheight()
        width = min(room - 2 * px(32), px(self.widest))
        self._view.itemconfigure(self._item, width=max(1, width))
        free = self._view.winfo_height() - height
        self._view.coords(self._item, (room - width) // 2, max(0, free // 2) * self.centred)
        self._view.configure(scrollregion=(0, 0, room, height))
        if height > self._view.winfo_height() > 1:
            self._bar.place(in_=self._view, relx=1, x=-px(4), rely=0, relheight=1, anchor="ne")
        else:
            self._bar.place_forget()
            self._view.yview_moveto(0)

    def _show(self, event: Any) -> None:
        """Brings the control that Tab went to into sight."""
        height, room = self.winfo_reqheight(), self._view.winfo_height()
        if height <= room or not str(event.widget).startswith(f"{self}."):
            return
        top = event.widget.winfo_rooty() - self.winfo_rooty()
        bottom, seen = top + event.widget.winfo_height(), self._view.canvasy(0)
        if top < seen or bottom > seen + room:
            self._view.yview_moveto(max(0, (top + bottom - room) / 2) / height)

    def _wheel(self, event: Any) -> None:
        if self.winfo_reqheight() > self._view.winfo_height():
            self._view.yview_scroll(-1 if event.delta > 0 else 1, "units")

    @contextlib.contextmanager
    def new_page(self) -> Iterator[None]:
        """Takes the old page away; the new one shows only when all of it has its place."""
        self._view.itemconfigure(self._item, state="hidden")
        try:
            for old in self.winfo_children():
                old.destroy()
            yield
            self.update_idletasks()
            self._fit()
            self._view.yview_moveto(0)
        finally:
            self._view.itemconfigure(self._item, state="normal")


_DARK, _CORNERS, _LINE, _TITLE_BAR = 20, 33, 34, 35  # what Windows can change on a frame
_ROUND, _ROUND_SMALL = 2, 3


def _frame(frame: str, looks: dict[int, int]) -> None:
    """Asks Windows for this look of the window ``frame`` (Tk's name of its handle).
    An older Windows leaves out what it does not know."""
    if sys.platform != "win32":
        return
    import ctypes

    paint = ctypes.WinDLL("dwmapi").DwmSetWindowAttribute
    for attribute, value in looks.items():
        paint(ctypes.c_void_p(int(frame, 16)), attribute, ctypes.byref(ctypes.c_int(value)), 4)


def _for_windows(colour: str) -> int:
    r, g, b = (int(colour[i : i + 2], 16) for i in (1, 3, 5))
    return r | g << 8 | b << 16


def dark_frame(window: tk.Misc, colour: str = BG) -> None:
    """Round corners, a thin line and a title bar in the colour of the page (Windows 11), or
    a dark title bar (10)."""
    window.update_idletasks()
    if sys.platform == "darwin":
        from jarvis_desktop import overlay_mac

        overlay_mac.dark(window, colour)
        return
    looks = {_DARK: 1, _TITLE_BAR: _for_windows(colour)}
    _frame(window.winfo_toplevel().wm_frame(), looks)
    round_corners(window, BORDER_HI)


def round_corners(window: tk.Misc, line: str) -> None:
    """Round corners and a thin line (Windows 11)."""
    looks = {_CORNERS: _ROUND, _LINE: _for_windows(line)}
    _frame(window.winfo_toplevel().wm_frame(), looks)


def corner(window: tk.Tk) -> int:
    """How round Windows draws the corners of this window now, in pixels."""
    if sys.platform != "win32" or sys.getwindowsversion().build < 22000:
        return 0
    return 0 if window.state() == "zoomed" else px(8)


def place_over(window: tk.Toplevel, root: tk.Tk) -> None:
    """In the middle of the JARVIS window, or of the screen while that is hidden."""
    window.update_idletasks()
    w, h = window.winfo_reqwidth(), window.winfo_reqheight()
    if root.winfo_viewable():
        window.transient(root)
        x = root.winfo_rootx() + (root.winfo_width() - w) // 2
        y = root.winfo_rooty() + (root.winfo_height() - h) // 3
    else:
        x, y = (root.winfo_screenwidth() - w) // 2, (root.winfo_screenheight() - h) // 3
    window.geometry(f"+{max(0, x)}+{max(0, y)}")


def ask(
    root: tk.Tk,
    title: str,
    text: str,
    answers: Sequence[tuple[str, str]] = (("OK", "Primary"),),
) -> int | None:
    """A question over the window. The number of the answer; None when it was closed.

    ``answers`` are (words, button style), the last one is the main one. Enter takes the
    answer that has the focus, which never is one that removes something.
    """
    chosen: list[int] = []
    win = tk.Toplevel(root)
    win.withdraw()
    win.title("JARVIS")
    win.configure(bg=CARD)
    win.resizable(False, False)
    frame = ttk.Frame(win, style="Card.TFrame", padding=px(24))
    frame.pack()
    ttk.Label(frame, text=title, style="Card.Name.TLabel", font=font(12, True)).pack(anchor="w")
    ttk.Label(frame, text=text, style="Card.Text.TLabel", wraplength=px(380), justify=start()).pack(
        anchor="w", pady=(px(8), px(24))
    )
    row = ttk.Frame(frame, style="Card.TFrame")
    row.pack(anchor="e")

    def answer(n: int) -> None:
        chosen.append(n)
        win.destroy()

    buttons = []
    for n, (words, style) in enumerate(answers):
        b = button(row, tr(words), lambda n=n: answer(n), style)  # type: ignore[misc]
        b.pack(side="left", padx=(px(8) if n else 0, 0))
        b.bind("<Return>", lambda _e, n=n: answer(n))  # type: ignore[misc]
        buttons.append(b)
    win.bind("<Escape>", lambda _e: win.destroy())
    place_over(win, root)
    dark_frame(win)
    win.deiconify()
    win.lift()
    safe = [b for b, (_words, look) in zip(buttons, answers, strict=True) if look != "Danger"]
    (safe or buttons)[-1].focus_set()
    with contextlib.suppress(tk.TclError):  # not visible yet on some systems
        win.grab_set()
    root.wait_window(win)
    return chosen[0] if chosen else None
