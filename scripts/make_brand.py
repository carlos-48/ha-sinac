"""Generate the brand images (original artwork: a water drop with a flask)."""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent.parent / "custom_components" / "sinac" / "brand"
S = 2048  # supersampling canvas


def drop_polygon(cx: float, cy: float, r: float, tip_y: float) -> list[tuple[float, float]]:
    """Return a convex teardrop: a circle joined to the tip by tangent lines."""
    theta = math.acos(r / (cy - tip_y))
    first = math.pi / 2 - theta
    sweep = 2 * math.pi - 2 * theta
    steps = 720
    points: list[tuple[float, float]] = [(cx, tip_y)]
    for i in range(steps + 1):
        a = first - sweep * i / steps
        points.append((cx + r * math.cos(a), cy - r * math.sin(a)))
    return points


def draw_icon(*, dark: bool) -> Image.Image:
    """Draw the icon on a large canvas."""
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    teal = (77, 208, 225, 255) if dark else (0, 151, 167, 255)
    liquid = (0, 131, 143, 255) if dark else (128, 222, 234, 255)
    white = (255, 255, 255, 255)
    cx, cy, r = S / 2, S * 0.62, S * 0.37
    d.polygon(drop_polygon(cx, cy, r, S * 0.02), fill=teal)
    top, shoulder, bottom = cy - r * 0.62, cy - r * 0.18, cy + r * 0.56
    neck, base = r * 0.17, r * 0.60
    level = cy + r * 0.16
    at_level = neck + (base - neck) * (level - shoulder) / (bottom - shoulder)
    width = int(S * 0.034)
    d.polygon(
        [
            (cx - at_level, level),
            (cx + at_level, level),
            (cx + base, bottom),
            (cx - base, bottom),
        ],
        fill=liquid,
    )
    outline = [
        (cx - neck, top),
        (cx - neck, shoulder),
        (cx - base, bottom),
        (cx + base, bottom),
        (cx + neck, shoulder),
        (cx + neck, top),
    ]
    d.line(outline, fill=white, width=width, joint="curve")
    lip = neck * 1.6
    d.line((cx - lip, top, cx + lip, top), fill=white, width=width)
    for x, y, size in ((-0.16, 0.36, 0.055), (0.12, 0.30, 0.075), (0.02, 0.46, 0.045)):
        bx, by, br = cx + r * x, cy + r * y, r * size
        d.ellipse((bx - br, by - br, bx + br, by + br), fill=white)
    return img


def main() -> None:
    """Write every brand image."""
    OUT.mkdir(parents=True, exist_ok=True)
    for dark in (False, True):
        icon = draw_icon(dark=dark)
        prefix = "dark_" if dark else ""
        for size, suffix in ((256, ""), (512, "@2x")):
            icon.resize((size, size), Image.Resampling.LANCZOS).save(
                OUT / f"{prefix}icon{suffix}.png", optimize=True
            )


if __name__ == "__main__":
    main()
