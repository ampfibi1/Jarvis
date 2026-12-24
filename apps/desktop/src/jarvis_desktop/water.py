"""The water in the bar: how it moves, and one picture of it.

Movement: swells travel like deep-water waves (long ones faster, crests sharper than
troughs), on top of a small simulation that sloshes and is reflected by both ends when
the bar is dragged, touched or changes. Light: a net of caustics slides through the
water, crests let light through, and bubbles rise while JARVIS works.
"""

from __future__ import annotations

import math
import random
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING

from jarvis_desktop.island import PADDING, RGB, SHADOW, STOP_SIZE, Look

if TYPE_CHECKING:
    from PIL import Image

DEEP: RGB = (7, 28, 39)
WHITE: RGB = (255, 255, 255)
RED: RGB = (217, 54, 62)
DARK_RED: RGB = (128, 14, 28)

COLUMNS = 48
_LONGEST = 0.019  # radians per pixel of the longest swell
_SWELLS = ((0.019, 0.5), (0.037, 0.27), (0.071, 0.15), (0.148, 0.08))


class Pool:
    """Water between two walls: neighbouring columns pull at each other."""

    SPEED = 46.0  # columns per second a ripple travels
    CALMING = 1.5

    def __init__(self, seed: int = 1) -> None:
        self.heights = [0.0] * COLUMNS  # up is positive, 1 = the height of the pill
        self._speeds = [0.0] * COLUMNS
        self._rng = random.Random(seed)  # noqa: S311 - only moves water

    def poke(self, at: float, force: float) -> None:
        """Push the surface at ``at`` (0..1 of the width); the water beside it rises."""
        middle = at * (COLUMNS - 1)
        for i in range(COLUMNS):
            d = (i - middle) / 2.6
            self._speeds[i] -= force * (1 - d * d) * math.exp(-d * d / 2)

    def step(self, dt: float, push: float = 0.0, wind: float = 0.0) -> None:
        """``push``: sideways speed-up of the bar. ``wind``: how restless the water is."""
        if self._rng.random() < wind * dt * 5:
            self.poke(self._rng.random(), self._rng.uniform(-0.5, 0.5) * min(1.0, wind * 2))
        u, v = self.heights, self._speeds
        steps = max(1, math.ceil(min(dt, 0.1) / 0.012))
        h = min(dt, 0.1) / steps
        pull = self.SPEED * self.SPEED * h
        for _ in range(steps):
            keep = 1 - self.CALMING * h
            for i in range(COLUMNS):
                left, right = u[max(0, i - 1)], u[min(COLUMNS - 1, i + 1)]
                tilt = push * (0.5 - i / (COLUMNS - 1)) * h
                v[i] = (v[i] + pull * (left + right - 2 * u[i]) + tilt) * keep
            mean = sum(u) / COLUMNS  # no water is lost or added
            for i in range(COLUMNS):
                u[i] = max(-0.22, min(0.22, u[i] - mean + v[i] * h))

    @property
    def calm(self) -> bool:
        return max(map(abs, self.heights)) < 0.004


def wave_height(x: float, t: float, layer: int) -> float:
    """-1..1, up is positive. Longer swells run faster and their crests are sharp."""
    total = 0.0
    for i, (k, part) in enumerate(_SWELLS):
        turn = math.tau * t * math.sqrt(k / _LONGEST) * (1.0 if layer == 0 else 0.62)
        s = math.exp(math.sin(x * k - turn + i * 2.1 + layer * 1.9) - 1)  # e^-2 .. 1
        total += part * ((s - 0.1353) / 0.8647 * 2 - 1)
    return total


def _mix(a: RGB, b: RGB, by: float) -> RGB:
    r, g, blue = (round(p + (q - p) * by) for p, q in zip(a, b, strict=True))
    return r, g, blue


DEPTHS = 14


@lru_cache(maxsize=64)
def _depths(water: RGB, strength: float) -> list[tuple[int, int, int, int]]:
    """Colours from the surface down: lit at the top, dark and dense below."""
    lit, dark = _mix(water, WHITE, 0.12), _mix(water, DEEP, 0.76)
    out = []
    for i in range(DEPTHS):
        depth = i / (DEPTHS - 1)
        alpha = (0.46 + 0.42 * min(1.0, depth * 1.5)) * strength
        out.append((*_mix(lit, dark, depth**0.55), round(255 * alpha)))
    return out


@lru_cache(maxsize=4)
def _net(height: int) -> Image.Image:
    """The net of light, flattened (we look at it from the side) and three times as wide."""
    from PIL import Image

    with Image.open(Path(__file__).with_name("assets") / "caustics.png") as picture:
        tile = picture.convert("L")
    tile = tile.resize((round(tile.width * height / 76), height), Image.Resampling.BICUBIC)
    wide = Image.new("L", (tile.width * 3, height))
    for i in range(3):
        wide.paste(tile, (i * tile.width, 0))
    return wide


def _light(width: int, height: int, flow: float) -> Image.Image:
    """Moving light under water: only where two sliding nets meet is it bright."""
    from PIL import Image, ImageChops

    net = _net(height)
    tile = net.width // 3
    a = ImageChops.offset(
        net, -round((flow * 0.21 % 1) * tile), round(height * 0.12 * math.sin(flow * 2))
    )
    b = ImageChops.offset(net, round((flow * 0.13 % 1) * tile) + tile // 2, height // 3)
    both = ImageChops.darker(a, b)
    if width > both.width:
        both = both.resize((width, height), Image.Resampling.BILINEAR)
    return both.crop((0, 0, width, height))


@lru_cache(maxsize=24)
def _glass(width: int, height: int, unit: float) -> tuple[Image.Image, Image.Image]:
    """The clear shell over the water, and its shape as a mask.

    Light comes from the top left: a gloss along the upper edge, a bright rim there and
    a fainter one where the light leaves again at the bottom right.
    """
    from PIL import Image, ImageChops, ImageDraw, ImageFilter

    corner = height // 2
    box = (0, 0, width - 1, height - 1)
    shape = Image.new("L", (width, height), 0)
    ImageDraw.Draw(shape).rounded_rectangle(box, corner, fill=255)

    # The edge of thick glass bends the light: darker just inside the rim.
    inner = Image.new("L", (width, height), 0)
    inset = max(1, round(3.2 * unit))
    ImageDraw.Draw(inner).rounded_rectangle(
        (inset, inset, width - 1 - inset, height - 1 - inset), corner - inset, fill=255
    )
    inner = inner.filter(ImageFilter.GaussianBlur(2.4 * unit))
    shell = Image.new("RGBA", (width, height), (*DEEP, 0))
    shell.putalpha(ImageChops.invert(inner).point([round(i * 0.42) for i in range(256)]))

    gloss = Image.new("L", (width, height), 0)
    side = corner * 0.62
    ImageDraw.Draw(gloss).rounded_rectangle(
        (side, 2.2 * unit, width - side, height * 0.36), height * 0.17, fill=105
    )
    fade = Image.linear_gradient("L").resize((width, height)).point([255 - i for i in range(256)])
    gloss = ImageChops.multiply(gloss.filter(ImageFilter.GaussianBlur(1.3 * unit)), fade)
    white = Image.new("RGBA", (width, height), (255, 255, 255, 0))
    white.putalpha(gloss)
    shell = Image.alpha_composite(shell, white)

    rim = Image.new("L", (width, height), 0)
    ImageDraw.Draw(rim).rounded_rectangle(box, corner, outline=255, width=max(2, round(1.1 * unit)))
    light = Image.new("L", (3, 2))
    light.putdata([235, 150, 90, 70, 105, 190])
    light = light.resize((width, height), Image.Resampling.BICUBIC)
    white.putalpha(ImageChops.multiply(rim, light))
    return Image.alpha_composite(shell, white), shape


@lru_cache(maxsize=8)
def _drop_light(size: int) -> tuple[Image.Image, Image.Image]:
    """What does not move on the red drop: shade at its edge, and the light on it."""
    from PIL import Image, ImageDraw, ImageFilter

    edge = Image.new("L", (size, size), 185)
    inset = size * 0.1
    ImageDraw.Draw(edge).ellipse((inset, inset * 0.7, size - inset, size - inset * 1.3), fill=0)
    edge = edge.filter(ImageFilter.GaussianBlur(size * 0.07))
    shade = Image.new("RGBA", (size, size), (84, 4, 16, 0))
    shade.putalpha(edge)

    light = Image.new("L", (size, size), 0)
    pen = ImageDraw.Draw(light)
    # Light leaves a drop opposite to where it came in: a soft crescent low on the right.
    pen.ellipse((size * 0.2, size * 0.2, size * 0.9, size * 0.92), fill=120)
    pen.ellipse((size * 0.13, size * 0.1, size * 0.83, size * 0.82), fill=0)
    light = light.filter(ImageFilter.GaussianBlur(size * 0.035))
    window = Image.new("L", (size, size), 0)
    ImageDraw.Draw(window).ellipse((size * 0.19, size * 0.1, size * 0.52, size * 0.24), fill=235)
    window = window.rotate(
        24, center=(size * 0.35, size * 0.17), resample=Image.Resampling.BILINEAR
    )
    window = window.filter(ImageFilter.GaussianBlur(size * 0.02))
    light.paste(255, (0, 0), window)
    shine = Image.new("RGBA", (size, size), (*WHITE, 0))
    shine.putalpha(light)
    return shade, shine


def stop_drop(size: int, flow: float, hot: bool = False) -> Image.Image:
    """The STOP button: a drop of red water, never quite still, with the stop sign in it."""
    from PIL import Image, ImageChops, ImageDraw

    s = size * 3
    c = s / 2
    t = flow * math.tau
    outline = []
    for i in range(72):
        a = i / 72 * math.tau
        r = c * (0.93 + 0.026 * math.sin(2 * a + t * 1.1) + 0.02 * math.sin(3 * a - t * 1.7))
        outline.append((c + r * math.cos(a), c + r * math.sin(a)))
    shape = Image.new("L", (s, s), 0)
    ImageDraw.Draw(shape).polygon(outline, fill=255)

    red = _mix(RED, WHITE, 0.14) if hot else RED
    body = Image.new("RGBA", (s, s), (*_mix(red, DARK_RED, 0.75), 255))
    pen = ImageDraw.Draw(body)
    level = 0.27

    def surface(phase: float, height: float) -> list[tuple[float, float]]:
        swell = [math.sin(x / 24 * 5.2 - t * 1.5 + phase) for x in range(25)]
        tilt = 0.05 * math.sin(t * 0.9)
        return [
            (x / 24 * s, s * (height - 0.045 * swell[x] + tilt * (x / 12 - 1))) for x in range(25)
        ]

    far, near = surface(1.7, level - 0.07), surface(0, level)
    pen.polygon([*far, (s, s), (0, s)], fill=(*_mix(red, WHITE, 0.32), 255))
    for i in range(8):
        down = s * 0.75 * i / 8
        shade = _mix(_mix(red, WHITE, 0.05), DARK_RED, (i / 7) ** 1.2 * 0.62)
        pen.polygon([*[(x, y + down) for x, y in near], (s, s), (0, s)], fill=(*shade, 255))
    glint = _light(s, s, flow * 1.4 + 0.3)
    under = Image.new("L", (s, s), 0)
    ImageDraw.Draw(under).polygon([*near, (s, s), (0, s)], fill=120)
    warm = Image.new("RGBA", (s, s), (255, 176, 168, 0))
    warm.putalpha(ImageChops.multiply(glint, under))
    body = Image.alpha_composite(body, warm)
    ImageDraw.Draw(body).line(near, fill=(255, 214, 210, 255), width=max(2, round(s * 0.022)))

    shade_layer, shine = _drop_light(s)
    body = Image.alpha_composite(Image.alpha_composite(body, shade_layer), shine)
    q = c * 0.32
    pen = ImageDraw.Draw(body)
    y = c + s * 0.03
    pen.rounded_rectangle((c - q, y - q, c + q, y + q), q * 0.42, fill=(*WHITE, 255))
    body.putalpha(shape)
    return body.convert("RGBa").reduce(3)


def _bubbles(
    pen: object,
    xs: Sequence[float],
    near: Sequence[float],
    size: tuple[int, int],
    unit: float,
    flow: float,
) -> None:
    """A few small ones that swing on their way up and burst at the surface."""
    from PIL import ImageDraw

    assert isinstance(pen, ImageDraw.ImageDraw)
    width, height = size
    for i in range(max(2, round(width / unit / 46))):
        way = (flow * (0.42 + 0.13 * (i % 3)) + i * 0.377) % 1
        x = ((i * 0.618 + 0.13) % 1) * width + math.sin(way * 9 + i) * 2.2 * unit
        top = near[min(len(near) - 1, max(0, round(x / (xs[1] - xs[0]))))]
        y = height - (height - top) * way
        r = (0.7 + 0.35 * (i % 3) + 0.5 * way) * unit
        if y - r < top:
            continue
        pen.ellipse(
            (x - r, y - r, x + r, y + r), outline=(*WHITE, 120), width=max(1, round(unit * 0.4))
        )
        dot = r * 0.35
        pen.ellipse((x - dot * 1.6, y - dot * 1.6, x, y), fill=(*WHITE, 200))


def draw(
    width: float,
    height: float,
    flow: float,
    look: Look,
    *,
    ripples: Sequence[float] = (),
    scale: float = 1.0,
    text: Image.Image | None = None,
    text_alpha: float = 1.0,
    stop: bool = False,
    stop_hot: bool = False,
) -> Image.Image:
    """One picture of the pill: a clear glass capsule with water in it.

    What is not water stays see-through, so the desktop shows behind it. The water is
    seen a little from above: its far edge, the lit surface, then the near side, which
    gets darker with depth. Returns "RGBa" (premultiplied). ``flow`` is how far the
    water has moved, ``ripples`` the heights of a Pool; ``text`` is a mask ("L") as high
    as the pill.
    """
    from PIL import Image, ImageChops, ImageDraw

    aa = 2  # drawn at twice the size, then shrunk for smooth edges
    w, h = max(8, round(width * scale)), max(6, round(height * scale))
    big_w, big_h = w * aa, h * aa
    unit = scale * aa
    talking = text is not None and text_alpha > 0
    # Words need a darker pane behind them, or white text is lost on a white window.
    dim = 0.16 + (0.5 * text_alpha if talking else 0.0)
    strength = 1.0 - (0.25 * text_alpha if talking else 0.0)
    body = Image.new("RGBA", (big_w, big_h), (*DEEP, round(255 * dim)))

    step = max(3, round(3 * unit))
    xs = list(range(0, big_w + step, step))
    level = big_h * (1 - look.fill)

    def edge(layer: int, lift: float, swell: float, slosh: float) -> list[float]:
        out = []
        for x in xs:
            at = min(1.0, x / big_w)
            up = swell * wave_height(x / unit, flow, layer)
            if ripples:
                spot = at * (len(ripples) - 1)
                i = min(len(ripples) - 2, int(spot))
                up += slosh * (ripples[i] + (ripples[i + 1] - ripples[i]) * (spot - i))
            # Water climbs a little where it touches the glass.
            wall = min(x, max(0, big_w - x)) / (5 * unit)
            up += 0.09 * math.exp(-wall)
            out.append(level - lift - big_h * up)
        return out

    near = edge(0, 0, look.swell, 1.0)
    behind = edge(1, big_h * 0.15, look.swell * 0.55, 0.6)
    far = [min(a, b - unit) for a, b in zip(behind, near, strict=True)]

    def below(line: Sequence[float], down: float = 0.0) -> list[tuple[float, float]]:
        return [
            (0, big_h),
            *((x, y + down) for x, y in zip(xs, line, strict=True)),
            (xs[-1], big_h),
        ]

    # The surface between the far and the near edge, brighter towards us.
    pane = Image.new("RGBA", (big_w, big_h), (0, 0, 0, 0))
    pen = ImageDraw.Draw(pane)
    bands = 4
    for i in range(bands):
        upper = [f + (n - f) * i / bands for f, n in zip(far, near, strict=True)]
        shade = _mix(_mix(look.water, DEEP, 0.45), _mix(look.water, WHITE, 0.3), i / (bands - 1))
        pen.polygon(below(upper), fill=(*shade, round((90 + 30 * i) * strength)))
    # The near side: each depth is painted over the one above it, down to the bottom.
    deepest = big_h * 0.95 - min(near)
    for i, colour in enumerate(_depths(look.water, round(strength, 2))):
        pen.polygon(below(near, deepest * i / DEPTHS), fill=colour)
    body = Image.alpha_composite(body, pane)

    # The net of light in the water, and paler on the surface, where it is a reflection.
    reach = Image.new("L", (big_w, big_h), 0)
    pen = ImageDraw.Draw(reach)
    pen.polygon(below(far), fill=round(110 * strength))
    for i in range(6):
        fade = round((150 - 20 * i) * strength)
        pen.polygon(below(near, (big_h - level) * i / 6), fill=fade)
    net = Image.new("RGBA", (big_w, big_h), (*_mix(look.water, WHITE, 0.7), 0))
    net.putalpha(ImageChops.multiply(_light(big_w, big_h, flow), reach))
    body = Image.alpha_composite(body, net)

    shine = Image.new("RGBA", (big_w, big_h), (*WHITE, 0))
    pen = ImageDraw.Draw(shine)
    _bubbles(pen, xs, near, (big_w, big_h), unit, flow)
    glowing = _mix(look.water, WHITE, 0.45)
    for i in range(len(xs) - 1):
        x, x2, y, y2 = xs[i], xs[i + 1], near[i], near[i + 1]
        # A crest is thin: light comes through it. A trough is not.
        high = min(1.0, max(0.0, (level - (y + y2) / 2) / (big_h * 0.16)))
        if high > 0.05:
            deep = big_h * 0.2 * high
            for part, alpha in ((1.0, 40), (0.5, 60)):
                lower = [(x2, y2 + deep * part), (x, y + deep * part)]
                pen.polygon(
                    [(x, y), (x2, y2), *lower], fill=(*glowing, round(alpha * high * strength))
                )
        # The slope that faces the light (top left) glitters, the other one does not.
        glow = min(1.0, max(0.0, 0.25 + (y - y2) / step * 2.4))
        pen.line(
            (x, y, x2, y2),
            fill=(*WHITE, round((45 + 205 * glow**1.5) * strength)),
            width=max(1, round((0.7 + 0.9 * glow) * unit)),
        )
        pen.line(
            (x, far[i], x2, far[i + 1]),
            fill=(*WHITE, round(60 * strength)),
            width=max(1, round(0.5 * unit)),
        )
    body = Image.alpha_composite(body, shine)

    shell, shape = _glass(big_w, big_h, unit)
    body = Image.alpha_composite(body, shell)
    body.putalpha(ImageChops.multiply(body.getchannel("A"), shape))
    small = body.convert("RGBa").reduce(aa)
    if text is not None and talking:
        room = (
            w - round(PADDING * scale) - round((STOP_SIZE + PADDING if stop else PADDING) * scale)
        )
        small = _write(small, text, text_alpha, scale, room)
    if stop:
        size = round((STOP_SIZE + 2) * scale)
        drop = stop_drop(size, flow, stop_hot)
        spot = (round(w - h / 2 - size / 2), round(h / 2 - size / 2))
        layer = Image.new("RGBa", small.size, (0, 0, 0, 0))
        layer.paste(drop, spot)
        small = Image.alpha_composite(small.convert("RGBA"), layer.convert("RGBA")).convert("RGBa")
    return small


def _write(
    picture: Image.Image, text: Image.Image, alpha: float, scale: float, room: int
) -> Image.Image:
    """The words, with a soft shadow that keeps them readable on bright water."""
    from PIL import Image, ImageFilter

    if room <= 0:
        return picture
    words = Image.new("L", picture.size, 0)
    cut = text.crop((0, 0, min(text.width, room), text.height))
    words.paste(cut, (round(PADDING * scale), (picture.height - text.height) // 2))
    words = words.point([round(i * alpha) for i in range(256)])
    shadow = words.filter(ImageFilter.GaussianBlur(1.8 * scale))
    shadow = shadow.point([min(255, round(i * 2.4)) for i in range(256)])
    out = picture.convert("RGBA")
    for ink, mask in ((DEEP, shadow), (WHITE, words)):
        layer = Image.new("RGBA", picture.size, (*ink, 0))
        layer.putalpha(mask)
        out = Image.alpha_composite(out, layer)
    return out.convert("RGBa")


@lru_cache(maxsize=24)
def drop_shadow(width: int, height: int, scale: float) -> Image.Image:
    """A soft shadow that lifts the glass off the desktop; SHADOW pixels wider all round."""
    from PIL import Image, ImageDraw, ImageFilter

    pad = round(SHADOW * scale)
    mask = Image.new("L", (width + 2 * pad, height + 2 * pad), 0)
    drop = round(2 * scale)
    pen = ImageDraw.Draw(mask)
    box = (pad, pad + drop, pad + width, pad + height + drop)
    pen.rounded_rectangle(box, height // 2, fill=120)
    mask = mask.filter(ImageFilter.GaussianBlur(3 * scale))
    pen = ImageDraw.Draw(mask)  # not under the glass: it is clear
    pen.rounded_rectangle((pad, pad, pad + width - 1, pad + height - 1), height // 2, fill=0)
    return Image.merge("RGBa", (*[Image.new("L", mask.size, 0)] * 3, mask))
