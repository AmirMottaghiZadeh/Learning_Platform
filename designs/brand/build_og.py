"""Rebuild the Open Graph card around the new mark.

Same layout and copy as the previous card: the app tile on the right, the
wordmark and tagline centred-left, the site address at the bottom.
"""
import io
from pathlib import Path

import cairosvg
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[2]
FONT = ROOT / "frontend/assets/fonts/Estedad"
MARK = ROOT / ".private/logo/pharmenta-mark.svg"
OUT = ROOT / "backend/apps/website/static/website/brand/og-image.png"

W, H = 1200, 630
INK = (10, 55, 57)
MID = (58, 110, 96)
SOFT = (90, 130, 118)
SURFACE = (237, 245, 240)


def background():
    base = Image.new("RGB", (W, H), SURFACE)
    draw = ImageDraw.Draw(base)
    for y in range(H):
        blend = y / H
        colour = tuple(round(a + (b - a) * blend) for a, b in
                       zip((233, 242, 236), (222, 236, 227)))
        draw.line([(0, y), (W, y)], fill=colour)
    # Right edge band, as in the previous card.
    draw.rectangle([W - 14, 0, W, H], fill=(31, 74, 66))
    return base


def tile(size=300, radius=64):
    png = cairosvg.svg2png(url=str(MARK), output_width=size, output_height=size)
    art = Image.open(io.BytesIO(png)).convert("RGBA")
    tile = Image.new("RGBA", (size, size), (255, 255, 255, 255))
    tile.alpha_composite(art)
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, size - 1, size - 1], radius=radius, fill=255)
    tile.putalpha(mask)
    return tile


def card():
    size, radius = 300, 64
    shadow = Image.new("RGBA", (size + 90, size + 90), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle(
        [40, 46, size + 40, size + 46], radius=radius, fill=(10, 55, 57, 34))
    shadow = shadow.filter(ImageFilter.GaussianBlur(18))
    face = Image.new("RGBA", (size + 90, size + 90), (0, 0, 0, 0))
    face.paste(tile(size, radius), (40, 40), tile(size, radius))
    return shadow, face


def main():
    canvas = background().convert("RGBA")
    shadow, face = card()
    canvas.alpha_composite(shadow, (800, 130))
    canvas.alpha_composite(face, (800, 130))

    draw = ImageDraw.Draw(canvas)
    bold = ImageFont.truetype(str(FONT / "Estedad-Bold.ttf"), 108)
    sub = ImageFont.truetype(str(FONT / "Estedad-Bold.ttf"), 46)
    body = ImageFont.truetype(str(FONT / "Estedad-Regular.ttf"), 33)
    small = ImageFont.truetype(str(FONT / "Estedad-Regular.ttf"), 30)
    rtl = {"direction": "rtl", "language": "fa", "anchor": "ra"}

    draw.text((744, 214), "فارمنتا", font=bold, fill=INK, **rtl)
    draw.text((744, 366), "اپ آموزشی دارویی", font=sub, fill=MID, **rtl)
    draw.text((744, 452), "درس‌نامه، فلش‌کارت، آزمون و دارونامهٔ فارسی", font=body, fill=SOFT, **rtl)
    draw.text((744, 496), "برای دانشجویان داروسازی و پزشکی", font=body, fill=SOFT, **rtl)
    draw.text((72, 540), "pharmenta.ir", font=small, fill=SOFT)

    canvas.convert("RGB").save(OUT, optimize=True)
    print(f"{OUT.relative_to(ROOT)}  {OUT.stat().st_size // 1024}K")


if __name__ == "__main__":
    main()
