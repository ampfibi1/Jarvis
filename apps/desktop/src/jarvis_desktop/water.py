"""The water of the bar: how it moves, and one picture of it.

It has no fixed shape. A small simulation sloshes the surface when the bar is dragged,
touched or has news, and throws threads and drops that fall back in or drip away. What
the water looks like is drawn by the graphics chip (water_gl.py, assets/water.glsl): light
bends where it enters and leaves, so there are clear places, streaks and dark edges.
PCs without OpenGL get a simpler picture.
"""

from __future__ import annotations

import logging
import math
import random
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from functools import cache, partial
from typing import TYPE_CHECKING, Any

from jarvis_desktop.island import RGB, STOP_LOOK, STOP_SIZE, Look
from jarvis_desktop.water_gl import Painter, Value

if TYPE_CHECKING:
    from PIL import Image

log = logging.getLogger(__name__)

POINTS = 12  # of the surface, left to right (u_ripple)
DROPS = 12  # at the same time (u_drop, u_stem)
GRAVITY = 330.0  # units per second, each second

Body = tuple[float, float, float, float]  # middle x, y and half width, half height


@dataclass
class Drop:
    x: float
    y: float
    vx: float
    vy: float
    size: float
    root: tuple[float, float]  # where the thread comes from that still holds it
    width: float  # of that thread
    tear: float  # seconds until the thread breaks
    splashes: bool = False  # when it falls in
    age: float = 0.0


class Water:
    """The surface between two ends (neighbouring points pull at each other), and drops."""

    def __init__(self, seed: int = 1) -> None:
        self.heights = [0.0] * POINTS  # up is positive, 1 = the thickness of the stream
        self._speeds = [0.0] * POINTS
        self.drops: list[Drop] = []
        self._rng = random.Random(seed)  # noqa: S311 - only moves water

    def poke(self, at: float, force: float) -> None:
        """Push the surface at ``at`` (0..1 of the width); the water beside it rises."""
        for i in range(POINTS):
            d = (i - at * (POINTS - 1)) / 1.3
            self._speeds[i] -= force * (1 - d * d) * math.exp(-d * d / 2)

    def _add(self, drop: Drop) -> None:
        if len(self.drops) < DROPS:
            self.drops.append(drop)

    def splash(self, body: Body, at: float, force: float, lean: float = 0.0) -> None:
        """A small crown: threads of water with a bead at the end. ``lean``: to one side."""
        some = self._rng.random
        count = 2 + int(force * 3)
        x, y = body[0] + (at * 2 - 1) * body[2] * 0.8, body[1] - body[3] * 0.45
        for i in range(count):
            side = i / (count - 1) * 2 - 1
            self._add(
                Drop(
                    x + side * 5,
                    y,
                    (side * 52 + lean * 90 + (some() - 0.5) * 20) * force,
                    -185 * (0.55 + 0.45 * some()) * force,
                    1.6 + some() * 2.2,
                    (x + side * 7, y),
                    2.2 + some() * 1.6,
                    0.28 + some() * 0.25,
                )
            )
        self.poke(at, force * 2.4)

    def pour(self, body: Body) -> None:
        """Water falls in from the edge of the screen above."""
        at = 0.35 + 0.4 * self._rng.random()
        x = body[0] + (at * 2 - 1) * body[2] * 0.8
        self._add(Drop(x, -3, 0, 70, 3.4, (x, -8), 3.2, 0.5, splashes=True))

    def drip(self, body: Body) -> None:
        """A drop gathers on the lower side, hangs on a thread and falls."""
        some = self._rng.random
        x = body[0] + (some() * 1.5 - 0.75) * body[2]
        y = body[1] + body[3] * 0.7
        self._add(Drop(x, y, 4 * some(), 4, 1.5 + some() * 1.6, (x, y), 3.0, 0.3 + some() * 0.12))

    def step(self, dt: float, body: Body, push: float = 0.0, wild: float = 0.0) -> None:
        """``push``: sideways speed-up of the bar. ``wild``: how restless the water is."""
        dt, some = min(dt, 0.1), self._rng.random
        if some() < wild * dt * 3:
            self.poke(some(), (some() - 0.5) * 2.4 * wild)
        if some() < (wild - 0.2) * dt * 2.2:
            self.splash(body, 0.12 + 0.76 * some(), 0.45 + 0.6 * wild)
        if some() < wild * dt * 1.3:
            self.drip(body)
        if abs(push) > 12 and some() < dt * 9:  # shaken hard, some of it is left behind
            behind = -1.0 if push > 0 else 1.0
            self.splash(body, 0.5 + behind * (0.1 + 0.35 * some()), 0.85, behind)

        steps = max(1, math.ceil(dt / 0.012))
        h = dt / steps
        u, v = self.heights, self._speeds
        for _ in range(steps):
            for i in range(POINTS):
                left, right = u[max(0, i - 1)], u[min(POINTS - 1, i + 1)]
                tilt = push * (0.5 - i / (POINTS - 1))
                pull = 150 * (left + right - 2 * u[i]) - 6 * u[i] + tilt
                v[i] = (v[i] + pull * h) * (1 - 1.7 * h)
            mean = sum(u) / POINTS  # no water is lost or added
            for i in range(POINTS):
                u[i] = max(-0.5, min(0.5, u[i] - mean + v[i] * h))

        kept = []
        for d in self.drops:
            d.age += dt
            d.vy += GRAVITY * dt
            d.x += d.vx * dt
            d.y += d.vy * dt
            at = (d.x - body[0]) / body[2]
            top = body[1] - body[3] * 0.6
            back = d.vy > 0 and abs(at) < 0.9 and top < d.y < body[1] and d.root[1] < body[1]
            if back and (d.splashes or d.age > d.tear):
                self.poke(at / 2 + 0.5, 1.6 if d.splashes else 0.25)
                if d.splashes:
                    self.splash(body, at / 1.6 + 0.5, 0.8)
            elif d.y < body[1] + 120:
                kept.append(d)
        self.drops = kept[:DROPS]

    @property
    def calm(self) -> bool:
        return not self.drops and max(map(abs, self.heights)) < 0.06

    def values(self) -> dict[str, Value]:
        """For the shader."""
        drops, stems = [0.0] * (4 * DROPS), [0.0] * (3 * DROPS)
        for i, d in enumerate(self.drops):
            drops[4 * i : 4 * i + 3] = [d.x, d.y, d.size]
            whole = 1 - d.age / d.tear
            if whole > 0:
                stems[3 * i : 3 * i + 3] = [*d.root, d.width * (0.35 + 0.65 * whole)]
        return {"u_ripple": list(self.heights), "u_drop": drops, "u_stem": stems}


def _part(colour: RGB) -> tuple[float, ...]:
    return tuple(c / 255 for c in colour)


def shape_values(
    size: tuple[float, float], body: Body, look: Look, flow: float, dense: float
) -> dict[str, Value]:
    """The shader's values for a body of water; without movement of its own."""
    return {
        "u_size": size,
        "u_body": body,
        "u_time": flow,
        "u_lit": _part(look.lit),
        "u_deep": _part(look.deep),
        "u_wild": look.wild,
        "u_dense": dense,
        "u_ripple": [0.0] * POINTS,
        "u_drop": [0.0] * (4 * DROPS),
        "u_stem": [0.0] * (3 * DROPS),
    }


@dataclass(frozen=True)
class Scene:
    """Everything one picture of the bar needs."""

    size: tuple[int, int]  # units; one unit is a pixel at 96 dpi
    scale: float
    water: Mapping[str, Value]
    words: Image.Image | None = None  # made by lettering()
    words_at: tuple[float, float] = (0, 0)  # left, middle
    words_alpha: float = 1.0
    stop_at: tuple[float, float] | None = None
    stop_hot: bool = False
    flow: float = field(default=0.0)


def lettering(mask: Image.Image, scale: float) -> Image.Image:
    """White words from their mask, with a soft shadow that keeps them readable."""
    from PIL import Image, ImageFilter

    pad = round(6 * scale)
    words = Image.new("L", (mask.width + 2 * pad, mask.height + 2 * pad), 0)
    words.paste(mask, (pad, pad))
    shadow = words.filter(ImageFilter.GaussianBlur(1.8 * scale))
    out = Image.new("RGBA", words.size, (4, 16, 30, 0))
    out.putalpha(shadow.point([min(235, round(i * 1.9)) for i in range(256)]))
    white = Image.new("RGBA", words.size, (255, 255, 255, 0))
    white.putalpha(words)
    return Image.alpha_composite(out, white).convert("RGBa")


def _over(base: Image.Image, top: Image.Image, x: int, y: int) -> None:
    """Lays ``top`` on ``base``; both have premultiplied colours."""
    from PIL import Image, ImageChops

    x0, y0 = max(0, x), max(0, y)
    box = (x0, y0, min(base.width, x + top.width), min(base.height, y + top.height))
    if box[0] >= box[2] or box[1] >= box[3]:
        return
    top = top.crop((x0 - x, y0 - y, box[2] - x, box[3] - y))
    rest = ImageChops.invert(top.getchannel(3))
    under = ImageChops.multiply(base.crop(box), Image.merge("RGBa", [rest] * 4))
    base.paste(ImageChops.add(under, top), box)


def paint(
    painter: Painter | None, size: tuple[float, float], scale: float, values: Mapping[str, Value]
) -> Image.Image:
    """One body of water as a picture ("RGBa") of ``size`` units."""
    from PIL import Image

    width, height = round(size[0] * scale), round(size[1] * scale)
    if painter is None:
        return _plain(width, height, scale, values)
    fine = 2 if scale < 1.75 else 1
    data = painter.paint(width, height, {**values, "u_unit": scale * fine}, fine)
    # A copy, because the picture gets words laid on it.
    return Image.frombuffer("RGBa", (width, height), data, "raw", "BGRa", 0, 1).copy()


def draw(painter: Painter | None, scene: Scene) -> Image.Image:
    """The whole bar: water, words and the STOP drop."""
    scale = scene.scale
    out = paint(painter, scene.size, scale, scene.water)
    if scene.words is not None and scene.words_alpha > 0:
        words = scene.words
        if scene.words_alpha < 1:
            words = words.point([round(i * scene.words_alpha) for i in range(256)] * 4)
        x = round((scene.words_at[0] - 6) * scale)
        _over(out, words, x, round(scene.words_at[1] * scale - words.height / 2))
    if scene.stop_at is not None:
        drop = stop_drop(painter, scale, scene.flow, scene.stop_hot)
        x, y = (round(c * scale - drop.width / 2) for c in scene.stop_at)
        _over(out, drop, x, y)
    return out


def stop_drop(painter: Painter | None, scale: float, flow: float, hot: bool = False) -> Image.Image:
    """The STOP button: a drop of red water, never quite still, with the stop sign in it."""
    from PIL import Image, ImageDraw

    side = STOP_SIZE + 10
    r = STOP_SIZE / 2 * (1.1 if hot else 1.0)
    body = (side / 2, side / 2, r * 1.04, r)
    look = Look((255, 196, 196), (214, 40, 54), 0, 0) if hot else STOP_LOOK
    values = shape_values((side, side), body, look, flow * 1.5, 0.95)
    drop = paint(painter, (side, side), scale, values)
    sign = Image.new("L", (drop.width * 4, drop.height * 4), 0)
    c, q = drop.width * 2, 4.2 * scale * 4
    ImageDraw.Draw(sign).rounded_rectangle((c - q, c - q, c + q, c + q), q * 0.4, fill=255)
    small = sign.reduce(4)
    _over(drop, Image.merge("RGBa", [small] * 4), 0, 0)
    return drop


def _plain(width: int, height: int, scale: float, values: Mapping[str, Value]) -> Image.Image:
    """Without the graphics chip: the same shape in flat colours that get deeper."""
    from PIL import Image, ImageDraw

    def many(name: str) -> Sequence[float]:
        value = values[name]
        return [value] if isinstance(value, int | float) else value

    def colour(name: str, light: float, alpha: int) -> tuple[int, ...]:
        return (*(round(255 * (c + (1 - c) * light)) for c in many(name)), alpha)

    s = scale * 2
    x0, y0, half, thick = many("u_body")
    t, ripple = many("u_time")[0], many("u_ripple")
    upper, lower = [], []
    for i in range(129):
        a = i / 64 - 1
        spot = (a + 1) / 2 * (POINTS - 1)
        k = min(POINTS - 2, int(spot))
        swell = ripple[k] + (ripple[k + 1] - ripple[k]) * (spot - k)
        long = min(1.0, max(0.0, half / thick - 1) / 2)
        x = a * half
        out = max(0.0, abs(x) - max(0.0, half - thick)) / thick
        tip = math.sqrt(max(0.0, 1 - out * out))  # round ends, as on a capsule
        middle = y0 - thick * swell + long * thick * 0.18 * math.sin(x * 0.042 - t * 1.3)
        up = thick * tip * (0.95 + 0.12 * math.sin(x * 0.06 - t * 1.7))
        down = thick * tip * (0.95 + 0.12 * math.sin(x * 0.05 - t * 1.1 + 2))
        upper.append(((x0 + x) * s, (middle - up) * s))
        lower.append(((x0 + x) * s, (middle + down) * s))
    picture = Image.new("RGBA", (width * 2, height * 2), (0, 0, 0, 0))
    pen = ImageDraw.Draw(picture)
    drops = many("u_drop")
    for i in range(DROPS):
        x, y, r = (c * s for c in drops[4 * i : 4 * i + 3])
        if r > 0:
            pen.ellipse((x - r, y - r, x + r, y + r), fill=colour("u_lit", 0.2, 230))
    for i in range(10):
        by = i / 10
        edge = [(p[0], p[1] + (q[1] - p[1]) * by * 0.8) for p, q in zip(upper, lower, strict=True)]
        lit, deep = colour("u_lit", 0, 210), colour("u_deep", 0, 235)
        shade = tuple(
            round(p + (q - p) * min(1.0, 0.25 + by)) for p, q in zip(lit, deep, strict=True)
        )
        pen.polygon([*edge, *reversed(lower)], fill=shade)
    pen.line(upper, fill=colour("u_lit", 0.7, 255), width=round(1.4 * s))
    pen.line(lower, fill=colour("u_lit", 0.3, 200), width=round(s))
    return picture.convert("RGBa").reduce(2).crop((0, 0, width, height))


class Studio:
    """Draws on a thread of its own, so that no window ever waits for a picture."""

    def __init__(self) -> None:
        self._hand = ThreadPoolExecutor(1, thread_name_prefix="water")
        self._painter: Painter | None = None
        self._hand.submit(self._open)

    def _open(self) -> None:
        try:
            self._painter = Painter()
        except (OSError, AttributeError) as e:
            log.info("the water is drawn without the graphics chip: %s", e)

    def ask(self, draw: Callable[..., Any], *how: Any, **more: Any) -> Future[Any]:
        """``draw(painter, *how)`` as soon as possible."""
        return self._hand.submit(lambda: partial(draw, self._painter)(*how, **more))


@cache
def studio() -> Studio:
    """The one for the whole program; made when the first water is shown."""
    return Studio()
