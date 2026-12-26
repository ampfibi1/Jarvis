"""Draw the JARVIS logo: a white ring with water in it.

    python scripts/make_icon.py

Run once; the outputs are committed. Writes packaging/windows/jarvis.ico (installer and
exe icon), packaging/mac/jarvis.icns, the window icon in apps/desktop, the phone and
browser icons in apps/mobile and the icon of the website.
"""

from __future__ import annotations

import itertools
import math
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
TOP = (24, 34, 56)
BOTTOM = (8, 11, 20)
WATER = (98, 210, 232)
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


def logo(size: int) -> Image.Image:
    """A ring with water in it, two waves (Mark in Icon.tsx), without a background."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    pen, half = ImageDraw.Draw(img), size / 2
    pen.ellipse(
        (0, 0, size - 1, size - 1),
        fill=(8, 13, 23, 255),
        outline=(*WHITE, 255),
        width=round(size * 0.09),
    )
    for y, wide, high in ((-0.04, 0.58, 0.15), (0.40, 0.38, 0.10)):
        for i in range(400):  # a round pen along the wave
            a = i / 199.5 - 1
            x, at, r = (
                half * (1 + a * wide),
                half * (1 + y + high * math.sin(a * math.pi)),
                size * 0.052,
            )
            pen.ellipse((x - r, at - r, x + r, at + r), fill=(*WATER, 255))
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
    img.alpha_composite(logo(d), ((s - d) // 2, (s - d) // 2))
    return img.resize((size, size), Image.Resampling.LANCZOS)


def main() -> None:
    ico = ROOT / "packaging" / "windows" / "jarvis.ico"
    sizes = [16, 24, 32, 48, 64, 128, 256]
    # Small ones are nearly all logo: the frame would leave too little of it.
    pictures = [draw(n, part=0.72 if n > 48 else 0.86) for n in sizes]
    pictures[-1].save(ico, sizes=[(n, n) for n in sizes], append_images=pictures[:-1])
    draw(64).save(ROOT / "apps" / "desktop" / "src" / "jarvis_desktop" / "assets" / "jarvis.png")
    # The icons of a Mac leave a margin around their plate, so that all look the same size.
    mac = Image.new("RGBA", (1024, 1024), (0, 0, 0, 0))
    mac.alpha_composite(draw(824), (100, 100))
    mac.save(ROOT / "packaging" / "mac" / "jarvis.icns")
    mobile = ROOT / "apps" / "mobile"
    draw(1024, rounded=False).save(mobile / "assets" / "icon.png")
    # Android adaptive icon: the logo only, inside the 66% safe zone.
    draw(1024, background=False, part=0.56).save(mobile / "assets" / "adaptive-icon.png")
    # Browsers. Phones cut their own corners, so Apple's fills the whole square.
    draw(192).save(mobile / "public" / "icon-192.png")
    draw(512).save(mobile / "public" / "icon-512.png")
    # Android cuts this one to its own shape: the logo stays in the middle.
    draw(512, rounded=False, part=0.56).save(mobile / "public" / "icon-maskable.png")
    draw(180, rounded=False).convert("RGB").save(mobile / "public" / "apple-touch-icon.png")
    draw(192).save(ROOT / "site" / "icon.png")
    print("wrote", ico)


if __name__ == "__main__":
    main()
