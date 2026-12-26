"""A see-through window over all others on a Mac, for the water ball.

It never takes the keyboard, a click on it leaves the program in front where it is, and it
is left out of pictures of the screen. Tk runs the event loop of the whole program on a Mac,
so a window of macOS's own kind lives in it like those of Tk. What the mouse does waits here
until Tk asks: Python must not be called by Tk while macOS calls it.
"""

from __future__ import annotations

import contextlib
import threading
from collections import deque
from collections.abc import Callable
from typing import Any

from PIL import Image

_BORDERLESS, _NONACTIVATING = 0, 1 << 7
_BUFFERED = 2
_ABOVE_ALL = 25  # as high as what is in the menu bar
# On every desktop, also over programs that fill the screen, and not in the list of windows.
_EVERYWHERE = 1 << 0 | 1 << 4 | 1 << 6 | 1 << 8
_MOVED, _ALWAYS, _ENTERED = 0x2, 0x80, 0x1


def animations_on() -> bool:  # pragma: no cover - Mac only
    """The person can switch them off: "Reduce motion"."""
    import AppKit

    return not AppKit.NSWorkspace.sharedWorkspace().accessibilityDisplayShouldReduceMotion()


def come_forward() -> None:  # pragma: no cover - Mac only
    import AppKit

    AppKit.NSApp.activateIgnoringOtherApps_(True)


def dark(window: Any) -> None:  # pragma: no cover - Mac only
    """The title bar in the colour of the page."""
    import AppKit

    if there := native(window.winfo_toplevel()):
        there.setAppearance_(AppKit.NSAppearance.appearanceNamed_("NSAppearanceNameDarkAqua"))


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
    """A click on it does not bring its program to the front."""
    window.setLevel_(_ABOVE_ALL)
    window.setCollectionBehavior_(_EVERYWHERE)
    if window.respondsToSelector_("_setPreventsActivation:"):
        window.performSelector_withObject_("_setPreventsActivation:", True)
    leave_out_of_pictures(window)


def leave_out_of_pictures(window: Any) -> None:  # pragma: no cover - Mac only
    window.setSharingType_(0)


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

        def mouseUp_(self, event: Any) -> None:
            at = self.convertPoint_fromView_(event.locationInWindow(), None)
            self.done.append(("click", at.x, at.y))

    return JarvisBallView


class Overlay:  # pragma: no cover - needs a real Mac
    def __init__(self) -> None:
        self.events: deque[tuple[str, float, float]] = deque(maxlen=50)
        self._window: Any = None
        self._view: Any = None

    def open(self, size: int) -> None:
        import AppKit

        room = ((0, 0), (size, size))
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
        leave_out_of_pictures(window)
        view = _view_class().alloc().initWithFrame_(room)
        view.done = self.events
        view.setWantsLayer_(True)
        view.layer().setContentsGravity_("resize")
        area = AppKit.NSTrackingArea.alloc().initWithRect_options_owner_userInfo_(
            room, _MOVED | _ENTERED | _ALWAYS, view, None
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
        self._window.setFrameTopLeftPoint_((x, height - y))

    def show(self) -> None:
        self._window.orderFrontRegardless()

    def hide(self) -> None:
        self._window.orderOut_(None)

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
        Quartz.CATransaction.begin()
        Quartz.CATransaction.setDisableActions_(True)  # else each picture fades in
        self._view.layer().setContentsScale_(scale)
        self._view.layer().setContents_(image)
        Quartz.CATransaction.commit()

    def close(self) -> None:
        if self._window is not None:
            self._window.close()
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
