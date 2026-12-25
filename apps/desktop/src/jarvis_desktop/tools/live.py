"""The live picture of the PC for one phone.

The phone asks for the picture after the one it has, and is answered as soon as there is
another one, mostly with only the part that changed. So a screen where nothing happens
costs nothing, and a slow connection gets fewer pictures instead of late ones.
"""

from __future__ import annotations

import asyncio
import io
import itertools
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from jarvis_desktop.tools.desktop import DesktopAdapter, Picture

WAIT_S = 4.0  # an answer comes at the latest after this, also when nothing changed
GAP_S = 0.05  # between two pictures
LOOK_S = (0.05, 0.25)  # between two looks at the screen: soon after a change, then calmly
CALM_S = 2.0
PART_AT_MOST = 0.4  # of the picture; a bigger change is sent as a whole picture
BLOCK = 16  # JPEG works in blocks: a part that begins with one has no seams

_ids = itertools.count(1)


@dataclass(frozen=True)
class Seen:
    """What the phone has: a whole picture, and on top of it one changed part."""

    number: int
    base_number: int
    base: Any  # PIL images
    now: Any
    asked: tuple[int, int]  # monitor and width
    place: tuple[int, int, float]
    raw: bytes


def _jpeg(image: Any) -> bytes:
    out = io.BytesIO()
    image.save(out, format="JPEG", quality=70)
    return out.getvalue()


def _changed(old: Any, new: Any) -> tuple[int, int, int, int] | None:
    from PIL import ImageChops

    box = ImageChops.difference(old, new).getbbox()
    if box is None:
        return None
    left, top, right, bottom = box
    return (
        left // BLOCK * BLOCK,
        top // BLOCK * BLOCK,
        min(new.width, -(-right // BLOCK) * BLOCK),
        min(new.height, -(-bottom // BLOCK) * BLOCK),
    )


class LiveScreen:
    def __init__(self) -> None:
        self._seen: Seen | None = None
        self._sent_at = 0.0
        self._one = asyncio.Lock()  # two tabs of a browser are one phone

    async def next(
        self, adapter: DesktopAdapter, monitor: int, max_width: int, after: int
    ) -> dict[str, Any] | None:
        """The picture that follows number `after`; None when nothing changed."""
        async with self._one:
            began = time.monotonic()
            await asyncio.sleep(max(0.0, self._sent_at + GAP_S - began))
            while True:
                answer = await asyncio.to_thread(self._look, adapter, monitor, max_width, after)
                now = time.monotonic()
                if answer is not None:
                    self._sent_at = now
                    return answer
                if now - began >= WAIT_S:
                    return None
                await asyncio.sleep(LOOK_S[now - self._sent_at > CALM_S])

    def _look(
        self, adapter: DesktopAdapter, monitor: int, max_width: int, after: int
    ) -> dict[str, Any] | None:
        asked = (monitor, max_width)
        seen = self._seen
        known = seen is not None and seen.number == after and seen.asked == asked
        picture = adapter.picture(*asked, unless=seen.raw if known and seen is not None else b"")
        return None if picture is None else self._answer(picture, asked, after)

    def _answer(
        self, picture: Picture, asked: tuple[int, int], after: int
    ) -> dict[str, Any] | None:
        image, seen = picture.image, self._seen
        place = (picture.origin_x, picture.origin_y, picture.scale)
        known = (
            seen is not None
            and seen.number == after
            and seen.asked == asked
            and seen.place == place
            and seen.now.size == image.size
        )
        number = next(_ids)
        answer = {
            "id": number,
            "mime": "image/jpeg",
            "width": image.width,
            "height": image.height,
            "origin_x": picture.origin_x,
            "origin_y": picture.origin_y,
            "scale": picture.scale,
            "monitor": picture.monitor,
        }
        if known and seen is not None:
            fresh = _changed(seen.now, image)
            if fresh is None:
                return None
            # Everything that is different from the whole picture, not only the newest change.
            # The same as the whole picture again: then the part shows just that.
            box = _changed(seen.base, image) or fresh
            left, top, right, bottom = box
            if (right - left) * (bottom - top) <= PART_AT_MOST * image.width * image.height:
                self._seen = Seen(
                    number, seen.base_number, seen.base, image, asked, place, picture.raw
                )
                part = {
                    "base": seen.base_number,
                    "left": left,
                    "top": top,
                    "width": right - left,
                    "height": bottom - top,
                }
                return {**answer, "data": _jpeg(image.crop(box)), "part": part}
        self._seen = Seen(number, number, image, image, asked, place, picture.raw)
        return {**answer, "data": _jpeg(image)}
