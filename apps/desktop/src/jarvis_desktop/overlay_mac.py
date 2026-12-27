"""A see-through window over all others on a Mac, for the water ball.

It never takes the keyboard, a click on it leaves the program in front where it is, and it
is left out of pictures of the screen. Tk runs the event loop of the whole program on a Mac,
so a window of macOS's own kind lives in it like those of Tk. What the mouse does waits here
until Tk asks.

One rule, or the program crashes: Tk must not call Python while Python calls macOS. Tk listens
to what windows do and works off what is waiting, also Python's, as soon as one is shown or
changes. So only ``later`` does such things, when no Python is running.
"""

from __future__ import annotations

import contextlib
import os
import threading
from collections import deque
from collections.abc import Callable
from typing import Any

from PIL import Image

_BORDERLESS, _NONACTIVATING = 0, 1 << 7
_BUFFERED = 2
_NOT_IN_PICTURES = 0
_ABOVE_ALL = 25  # as high as what is in the menu bar
# On every desktop, also over programs that fill the screen, and not in the list of windows.
_EVERYWHERE = 1 << 0 | 1 << 4 | 1 << 6 | 1 << 8
_MOVED, _ALWAYS, _ENTERED, _AS_LARGE_AS_IT_IS = 0x2, 0x80, 0x1, 0x200


def later(what: Any, selector: str, value: Any = None) -> None:  # pragma: no cover - Mac only
    """macOS does it by itself in a moment. Of what one object was asked, the order stays."""
    what.performSelector_withObject_afterDelay_(selector, value, 0)


def _change(window: Any, **values: Any) -> None:  # pragma: no cover - Mac only
    import AppKit

    values = AppKit.NSDictionary.dictionaryWithDictionary_(values)
    later(window, "setValuesForKeysWithDictionary:", values)


def animations_on() -> bool:  # pragma: no cover - Mac only
    """The person can switch them off: "Reduce motion"."""
    import AppKit

    return not AppKit.NSWorkspace.sharedWorkspace().accessibilityDisplayShouldReduceMotion()


def come_forward() -> None:  # pragma: no cover - Mac only
    import AppKit

    AppKit.NSApp.activateIgnoringOtherApps_(True)


def give_way() -> None:  # pragma: no cover - Mac only
    """Without a window JARVIS stays the program in front, and what the person types goes
    nowhere. The one whose window lies on top now gets the keys, like on Windows."""
    import AppKit
    import Quartz

    if not AppKit.NSApp.isActive():
        return
    what = Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements
    for window in Quartz.CGWindowListCopyWindowInfo(what, 0) or ():
        pid = window["kCGWindowOwnerPID"]
        if window.get("kCGWindowLayer") != 0 or not window.get("kCGWindowAlpha", 1):
            continue
        if pid == os.getpid():
            return  # a window of JARVIS is still open
        other = AppKit.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
        if other is not None:
            other.activateWithOptions_(AppKit.NSApplicationActivateIgnoringOtherApps)
            return


def dark(window: Any, colour: str) -> None:  # pragma: no cover - Mac only
    """The title bar in the colour of the page."""
    import AppKit

    if there := native(window.winfo_toplevel()):
        parts = [int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
        _change(
            there,
            appearance=AppKit.NSAppearance.appearanceNamed_("NSAppearanceNameDarkAqua"),
            titlebarAppearsTransparent=True,
            backgroundColor=AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(*parts, 1.0),
        )


def native(top: Any) -> Any:  # pragma: no cover - Mac only
    """The window of macOS behind this window of Tk. Its title says which one it is."""
    import AppKit

    title = str(top.title())
    top.title(mark := f"jarvis-{id(top)}")
    top.update_idletasks()
    try:
        for window in AppKit.NSApp.windows():
            if window.title() == mark:
                return window
    finally:
        top.title(title)
    return None


def in_window_thread(work: Callable[[], None]) -> None:  # pragma: no cover - Mac only
    """macOS lets only the first thread touch windows. Waits a moment until it did."""
    import AppKit

    if threading.current_thread() is threading.main_thread():
        work()
        return
    done = threading.Event()

    def run() -> None:
        work()
        done.set()

    AppKit.NSOperationQueue.mainQueue().addOperationWithBlock_(run)
    done.wait(0.5)


def stay_behind(window: Any) -> None:  # pragma: no cover - Mac only
    """Over all others, and the mouse goes through it: an ``Overlay`` takes the clicks. Tk
    would bring the whole program to the front with each of them."""
    _change(
        window,
        level=_ABOVE_ALL,
        collectionBehavior=_EVERYWHERE,
        ignoresMouseEvents=True,
        sharingType=_NOT_IN_PICTURES,
    )


def _view_class() -> Any:  # pragma: no cover - Mac only
    """Made once: macOS keeps the names of all kinds of views."""
    import AppKit
    import objc

    with contextlib.suppress(objc.error):
        return objc.lookUpClass("JarvisBallView")

    class JarvisBallView(AppKit.NSView):  # type: ignore[misc]
        done: deque[tuple[str, float, float]]

        def isFlipped(self) -> bool:
            return True  # counts from the top, like everything else here

        def acceptsFirstMouse_(self, _event: Any) -> bool:
            return True

        def mouseMoved_(self, event: Any) -> None:
            at = self.convertPoint_fromView_(event.locationInWindow(), None)
            self.done.append(("move", at.x, at.y))

        def mouseExited_(self, _event: Any) -> None:
            self.done.append(("leave", -1.0, -1.0))

        def mouseUp_(self, event: Any) -> None:
            at = self.convertPoint_fromView_(event.locationInWindow(), None)
            self.done.append(("click", at.x, at.y))

    return JarvisBallView


class Overlay:  # pragma: no cover - needs a real Mac
    def __init__(self) -> None:
        self.events: deque[tuple[str, float, float]] = deque(maxlen=50)
        self._at: tuple[float, float] | None = None
        self._size = (0, 0)
        self._window: Any = None
        self._view: Any = None

    def open(self, width: int, height: int) -> None:
        import AppKit

        room = ((0, 0), (width, height))
        window = AppKit.NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            room, _BORDERLESS | _NONACTIVATING, _BUFFERED, False
        )
        window.setReleasedWhenClosed_(False)
        window.setOpaque_(False)
        window.setBackgroundColor_(AppKit.NSColor.clearColor())
        window.setHasShadow_(False)
        window.setLevel_(_ABOVE_ALL)
        window.setCollectionBehavior_(_EVERYWHERE)
        window.setHidesOnDeactivate_(False)
        window.setBecomesKeyOnlyIfNeeded_(True)
        window.setSharingType_(_NOT_IN_PICTURES)
        view = _view_class().alloc().initWithFrame_(room)
        view.done = self.events
        view.setWantsLayer_(True)
        view.layer().setContentsGravity_("resize")
        at_once = AppKit.NSNull.null()  # else each picture fades in
        view.layer().setActions_({"contents": at_once, "contentsScale": at_once})
        area = AppKit.NSTrackingArea.alloc().initWithRect_options_owner_userInfo_(
            room, _MOVED | _ENTERED | _ALWAYS | _AS_LARGE_AS_IT_IS, view, None
        )
        view.addTrackingArea_(area)
        window.setContentView_(view)
        self._window, self._view = window, view

    def scale(self) -> float:
        """How many pixels one point has: 2 on most Macs."""
        import AppKit

        return float((self._window.screen() or AppKit.NSScreen.screens()[0]).backingScaleFactor())

    @staticmethod
    def area() -> tuple[int, int, int, int]:
        """The first screen without the menu bar and the Dock: left, top, width, height."""
        import AppKit

        screen = AppKit.NSScreen.screens()[0]
        whole, free = screen.frame(), screen.visibleFrame()
        top = whole.size.height - (free.origin.y + free.size.height)
        return int(free.origin.x), int(top), int(free.size.width), int(free.size.height)

    def move(self, x: float, y: float) -> None:
        """macOS counts from the bottom of the first screen."""
        import AppKit

        height = AppKit.NSScreen.screens()[0].frame().size.height
        if self._at != (x, height - y):
            self._at = x, height - y
            self._window.setFrameTopLeftPoint_(self._at)

    def resize(self, width: int, height: int) -> None:
        if self._size != (width, height):
            self._size, self._at = (width, height), None  # it grows from its bottom
            self._window.setContentSize_(self._size)

    def show(self) -> None:
        later(self._window, "orderFrontRegardless")

    def hide(self) -> None:
        later(self._window, "orderOut:")

    def takes_clicks(self, on: bool) -> None:
        self._window.setIgnoresMouseEvents_(not on)

    def put(self, picture: Image.Image, scale: float) -> None:
        """``picture``: RGBA, its colours already multiplied with how solid they are."""
        import Quartz

        width, height = picture.size
        data = Quartz.CGDataProviderCreateWithCFData(picture.tobytes())
        space = Quartz.CGColorSpaceCreateWithName(Quartz.kCGColorSpaceSRGB)
        image = Quartz.CGImageCreate(
            *(width, height, 8, 32, width * 4, space, Quartz.kCGImageAlphaPremultipliedLast),
            *(data, None, False, Quartz.kCGRenderingIntentDefault),
        )
        self._view.layer().setContentsScale_(scale)
        self._view.layer().setContents_(image)  # on the screen once Python is done

    def close(self) -> None:
        if self._window is not None:
            later(self._window, "close")
            self._window = None


def full_screen_app_in_front() -> bool:  # pragma: no cover - Mac only
    """A film or a game fills the first screen, also the place of the menu bar."""
    import AppKit
    import Quartz

    what = Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements
    size = AppKit.NSScreen.screens()[0].frame().size
    for window in Quartz.CGWindowListCopyWindowInfo(what, 0) or ():
        if window.get("kCGWindowLayer") == 0:
            at = window["kCGWindowBounds"]
            return bool(
                at["X"] <= 0
                and at["Y"] <= 0
                and at["Width"] >= size.width
                and at["Height"] >= size.height
            )
    return False
