"""Rasterise the traced mark into every icon size the app and site use.

The source SVG is vector, so each target is rendered natively at its size.
Sizes and transparency follow the files these replace.
"""
import io
from pathlib import Path

import cairosvg
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
LOGO = Path(__file__).resolve().parent
ICONS = ROOT / "frontend/assets/icons"
BRAND = ROOT / "backend/apps/website/static/website/brand"
IMG = ROOT / "backend/apps/website/static/website/img"
PUBLIC = ROOT / "frontend/public"


def render(svg_path, size, *, background=None, pad=0.0):
    """Render one square PNG; ``pad`` insets the mark inside the canvas."""
    png = cairosvg.svg2png(url=str(svg_path), output_width=size, output_height=size)
    image = Image.open(io.BytesIO(png)).convert("RGBA")
    if pad:
        inner = round(size * (1 - 2 * pad))
        art = image.resize((inner, inner), Image.LANCZOS)
        canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        canvas.paste(art, ((size - inner) // 2, (size - inner) // 2))
        image = canvas
    if background:
        flat = Image.new("RGBA", (size, size), background)
        flat.alpha_composite(image)
        return flat.convert("RGB")
    return image


def save(image, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, optimize=True)
    print(f"{path.relative_to(ROOT)}  {image.size[0]}px  {path.stat().st_size // 1024}K")


def main():
    mark = LOGO / "pharmenta-mark.svg"
    white = (255, 255, 255, 255)
    # Store icon: opaque white tile, mark fills most of the square.
    save(render(mark, 1024, background=white, pad=0.06), ICONS / "app-icon-1024.png")
    # Adaptive icon foreground: Android crops up to 66%, so keep the mark
    # inside the safe zone with no background.
    save(render(mark, 1024, pad=0.18), ICONS / "app-icon-foreground.png")
    # In-app logo: transparent, used at 40-96px.
    save(render(mark, 256, pad=0.02), ICONS / "app-logo.png")
    save(render(mark, 256, pad=0.02), IMG / "app-logo.png")
    # Site icons: transparent PNGs.
    save(render(mark, 512, pad=0.02), BRAND / "icon-512.png")
    save(render(mark, 192, pad=0.02), BRAND / "icon-192.png")
    save(render(mark, 96, pad=0.02), BRAND / "favicon-96x96.png")
    save(render(mark, 48, pad=0.02), BRAND / "favicon-48x48.png")
    save(render(mark, 32, pad=0.02), BRAND / "favicon-32x32.png")
    # iOS masks the tile itself, so it must be opaque.
    save(render(mark, 180, background=white, pad=0.08), BRAND / "apple-touch-icon.png")
    # Multi-resolution .ico.
    ico = render(mark, 256, pad=0.02)
    ico.save(BRAND / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48)])
    print(f"{BRAND.relative_to(ROOT)}/favicon.ico  multi  {(BRAND / 'favicon.ico').stat().st_size // 1024}K")
    # Expo web (app.pharmenta.ir) ships its own public icons.
    save(render(mark, 48, pad=0.02), PUBLIC / "favicon.png")
    save(render(mark, 180, background=white, pad=0.08), PUBLIC / "apple-touch-icon.png")
    save(render(mark, 192, pad=0.02), PUBLIC / "icon-192.png")
    save(render(mark, 512, pad=0.02), PUBLIC / "icon-512.png")
    # Maskable icons are cropped to a circle on Android; keep more margin.
    save(render(mark, 512, background=white, pad=0.22), PUBLIC / "icon-maskable-512.png")


if __name__ == "__main__":
    main()
