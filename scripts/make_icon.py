"""Draw the JARVIS icon: a glass ball with water, like the app's talk button.

    python scripts/make_icon.py

Run once; the outputs are committed. Writes packaging/windows/jarvis.ico (installer and
exe icon), the window icon in apps/desktop, and the phone and browser icons in
apps/mobile.
"""

from __future__ import annotations

import itertools
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
TOP = (18, 66, 86)
BOTTOM = (6, 19, 28)
WATER = (98, 210, 232)
DEEP = (4, 34, 44)
WHITE = (255, 255, 255)


def mix(a: tuple[int, ...], b: tuple[int, ...], by: float) -> tuple[int, ...]:
    return tuple(round(p + (q - p) * by) for p, q in zip(a, b, strict=True))


def column(size: int, start: float, colours: list[tuple[float, tuple[int, ...]]]) -> Image.Image:
    """A picture whose colour changes only from top (``start``) to bottom."""
    line = Image.new("RGBA", (1, size))
    for y in range(size):
        t = min(1.0, max(0.0, (y / size - start) / (1 - start)))
        (t0, c0), (t1, c1) = next(
            ((a, b) for a, b in itertools.pairwise(colours) if a[0] <= t <= b[0])
        )
        line.putpixel((0, y), (*mix(c0, c1, (t - t0) / (t1 - t0)), 255))
    return line.resize((size, size))


def ball(size: int) -> Image.Image:
    img = Image.new("RGBA", (size, size), (*DEEP, 235))

    def wave(level: float, height: float, phase: float) -> list[tuple[float, float]]:
        points = []
        for i in range(129):
            t = i / 128
            y = level + height * math.sin(t * math.tau * 0.95 + phase)
            points.append((t * size, y * size))
        return points

    far, near = wave(0.43, 0.035, 2.4), wave(0.54, 0.055, 0.2)
    back = column(
        size, 0.38, [(0, mix(WATER, DEEP, 0.45)), (0.4, mix(WATER, WHITE, 0.4)), (1, WATER)]
    )
    front = column(
        size,
        0.48,
        [(0, mix(WATER, WHITE, 0.15)), (0.35, mix(WATER, DEEP, 0.3)), (1, mix(WATER, DEEP, 0.85))],
    )
    for points, paint in ((far, back), (near, front)):
        mask = Image.new("L", (size, size), 0)
        ImageDraw.Draw(mask).polygon([(0, size), *points, (size, size)], fill=255)
        img.paste(paint, (0, 0), mask)
    pen = ImageDraw.Draw(img)
    pen.line(near, fill=(*mix(WATER, WHITE, 0.85), 255), width=round(size * 0.022), joint="curve")

    # Glass: darker at the edge, a gloss at the top left.
    edge = Image.new("L", (size, size), 150)
    inset = size * 0.1
    ImageDraw.Draw(edge).ellipse((inset, inset, size - inset, size - inset), fill=0)
    edge = edge.filter(ImageFilter.GaussianBlur(size * 0.05))
    img = Image.alpha_composite(
        img, Image.merge("RGBA", (*[Image.new("L", (size, size), v) for v in DEEP], edge))
    )
    gloss = Image.new("L", (size, size), 0)
    ImageDraw.Draw(gloss).ellipse((size * 0.2, size * 0.13, size * 0.56, size * 0.27), fill=215)
    gloss = gloss.rotate(24, center=(size * 0.38, size * 0.2)).filter(
        ImageFilter.GaussianBlur(size * 0.022)
    )
    img = Image.alpha_composite(
        img, Image.merge("RGBA", (*[Image.new("L", (size, size), 255)] * 3, gloss))
    )

    shape = Image.new("L", (size, size), 0)
    ImageDraw.Draw(shape).ellipse((0, 0, size - 1, size - 1), fill=255)
    ImageDraw.Draw(img).ellipse(
        (0, 0, size - 1, size - 1),
        outline=(*mix(WATER, WHITE, 0.75), 255),
        width=round(size * 0.035),
    )
    img.putalpha(shape)
    return img


def draw(
    size: int, rounded: bool = True, background: bool = True, part: float = 0.72
) -> Image.Image:
    s = max(size * 2, 512)  # draw large, then downscale for smooth edges
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    if background:
        mask = Image.new("L", (s, s), 0)
        radius = int(s * 0.22) if rounded else 0
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, s - 1, s - 1), radius=radius, fill=255)
        img.paste(column(s, 0, [(0, TOP), (1, BOTTOM)]), (0, 0), mask)
    d = round(s * part)
    glass = ball(d)
    img.alpha_composite(glass, ((s - d) // 2, (s - d) // 2))
    return img.resize((size, size), Image.Resampling.LANCZOS)


def main() -> None:
    ico = ROOT / "packaging" / "windows" / "jarvis.ico"
    sizes = [16, 24, 32, 48, 64, 128, 256]
    # Small ones are nearly all ball: the frame would leave too little of it.
    pictures = [draw(n, part=0.72 if n > 48 else 0.86) for n in sizes]
    pictures[-1].save(ico, sizes=[(n, n) for n in sizes], append_images=pictures[:-1])
    draw(64).save(ROOT / "apps" / "desktop" / "src" / "jarvis_desktop" / "assets" / "jarvis.png")
    mobile = ROOT / "apps" / "mobile"
    draw(1024, rounded=False).save(mobile / "assets" / "icon.png")
    # Android adaptive icon: the ball only, inside the 66% safe zone.
    draw(1024, background=False, part=0.56).save(mobile / "assets" / "adaptive-icon.png")
    # Browsers. Phones cut their own corners, so Apple's fills the whole square.
    draw(192).save(mobile / "public" / "icon-192.png")
    draw(512).save(mobile / "public" / "icon-512.png")
    draw(180, rounded=False).convert("RGB").save(mobile / "public" / "apple-touch-icon.png")
    print("wrote", ico)


if __name__ == "__main__":
    main()
