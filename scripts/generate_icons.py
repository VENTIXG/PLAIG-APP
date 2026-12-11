"""Generate the application icons (favicon, PWA and Apple touch icons) from the logo geometry.

The logo is the <Logo> component in apps/web/components/AppShell.tsx: a rounded indigo square with four
text lines, two of them offset, and a highlighted overlap. This script draws the same shapes with Pillow,
supersampled 8x and reduced with an area filter, so the output is reproducible without a browser:

    .venv/bin/python scripts/generate_icons.py

Outputs (commit them; rerun after changing the logo):
  apps/web/app/icon.svg                     browser tab icon (vector)
  apps/web/app/favicon.ico                  16, 32 and 48 px
  apps/web/app/apple-icon.png               180 px, opaque (iOS rounds the corners itself)
  apps/web/public/icons/icon-{192,512}.png           purpose "any": the rounded square, transparent corners
  apps/web/public/icons/icon-maskable-{192,512}.png  purpose "maskable": full bleed, content inside the safe zone
"""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "apps" / "web"

ACCENT = (0x2C, 0x45, 0xA8)  # --accent (light theme)
INK = (0xFF, 0xFF, 0xFF)  # --accent-ink (light theme)
HIGHLIGHT = (0xFD, 0xE6, 0x8A)  # --hl-1 (light theme)
SUPERSAMPLE = 8

# (x, y, width, height, opacity) in the logo's 28-unit view box; the highlight is drawn last
BARS = [(6, 7.5, 11, 2.2, 1.0), (6, 12, 8, 2.2, 0.85), (11, 16.5, 11, 2.2, 0.65), (11, 21, 7, 2.2, 0.5)]
MARK = (11, 12, 3, 2.2)
BAR_RADIUS = 1.1


def _blend(alpha: float) -> tuple[int, int, int]:
    """INK at `alpha` over ACCENT (the bars never overlap each other, so they can be drawn opaque)."""
    return tuple(round(alpha * i + (1 - alpha) * a) for i, a in zip(INK, ACCENT, strict=True))


def _bars(draw: ImageDraw.ImageDraw, unit: float, dx: float, dy: float) -> None:
    def box(x: float, y: float, w: float, h: float) -> list[float]:
        return [dx + x * unit, dy + y * unit, dx + (x + w) * unit - 1, dy + (y + h) * unit - 1]

    for x, y, w, h, alpha in BARS:
        draw.rounded_rectangle(box(x, y, w, h), radius=BAR_RADIUS * unit, fill=_blend(alpha))
    draw.rounded_rectangle(box(*MARK), radius=BAR_RADIUS * unit, fill=HIGHLIGHT)


def render_any(size: int) -> Image.Image:
    """The logo as drawn in the interface: a rounded square on a transparent background."""
    big = size * SUPERSAMPLE
    unit = big / 28
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([unit, unit, 27 * unit - 1, 27 * unit - 1], radius=6 * unit, fill=ACCENT + (255,))
    _bars(draw, unit, 0, 0)
    return img.resize((size, size), Image.Resampling.BOX)


def render_full_bleed(size: int, safe_radius: float = 0.38) -> Image.Image:
    """Opaque square for maskable and Apple icons: the platform applies its own shape (circle, squircle,
    rounded square). The text lines are centred and fit inside a circle of `safe_radius` x size, within the
    maskable safe zone (a circle of 40 % of the size)."""
    big = size * SUPERSAMPLE
    xs = [b[0] for b in BARS] + [b[0] + b[2] for b in BARS]
    ys = [b[1] for b in BARS] + [b[1] + b[3] for b in BARS]
    half_w, half_h = (max(xs) - min(xs)) / 2, (max(ys) - min(ys)) / 2
    unit = safe_radius * big / math.hypot(half_w, half_h)
    dx = big / 2 - (min(xs) + half_w) * unit
    dy = big / 2 - (min(ys) + half_h) * unit
    img = Image.new("RGB", (big, big), ACCENT)
    _bars(ImageDraw.Draw(img), unit, dx, dy)
    return img.resize((size, size), Image.Resampling.BOX)


SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 28 28">
  <rect x="1" y="1" width="26" height="26" rx="6" fill="#2c45a8"/>
  <rect x="6" y="7.5" width="11" height="2.2" rx="1.1" fill="#fff"/>
  <rect x="6" y="12" width="8" height="2.2" rx="1.1" fill="#fff" opacity="0.85"/>
  <rect x="11" y="16.5" width="11" height="2.2" rx="1.1" fill="#fff" opacity="0.65"/>
  <rect x="11" y="21" width="7" height="2.2" rx="1.1" fill="#fff" opacity="0.5"/>
  <rect x="11" y="12" width="3" height="2.2" rx="1.1" fill="#fde68a"/>
</svg>
"""


def main() -> None:
    icons = WEB / "public" / "icons"
    icons.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for size in (192, 512):
        render_any(size).save(icons / f"icon-{size}.png", optimize=True)
        render_full_bleed(size).save(icons / f"icon-maskable-{size}.png", optimize=True)
        written += [icons / f"icon-{size}.png", icons / f"icon-maskable-{size}.png"]
    render_full_bleed(180, safe_radius=0.4).save(WEB / "app" / "apple-icon.png", optimize=True)
    render_any(48).save(WEB / "app" / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48)])
    (WEB / "app" / "icon.svg").write_text(SVG, encoding="utf-8")
    written += [WEB / "app" / "apple-icon.png", WEB / "app" / "favicon.ico", WEB / "app" / "icon.svg"]
    for p in written:
        print(f"{p.relative_to(ROOT)}  {p.stat().st_size} bytes")


if __name__ == "__main__":
    main()
