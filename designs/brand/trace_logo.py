"""Trace the supplied logo raster into a clean, editable SVG.

The artwork is three flat fills (a dark leaf/monogram, a mid green leaf and a
pale leaf) plus a white capsule on top.  Each fill is separated by nearest
palette colour, traced with potrace and emitted as one path.  The result is
resolution independent; icons are rasterised from it afterwards.
"""
from pathlib import Path

import numpy as np
import potrace
from PIL import Image, ImageFilter

SRC = Path(__file__).resolve().with_name("source.jpg")
OUT = Path(__file__).resolve().parent
PALETTE = {  # sampled with k-means from the 640x640 source
    "dark": (0x0A, 0x37, 0x39),
    "mid": (0x77, 0xA1, 0x90),
    "light": (0x98, 0xBD, 0xA9),
}
WHITE = (0xFF, 0xFF, 0xFF)


def _xy(point):
    x, y = getattr(point, "x", point), getattr(point, "y", None)
    return float(x), float(y)


def _path_svg(path, scale=1.0, offset=(0.0, 0.0)):
    pieces = []
    for curve in path:
        sx, sy = _xy(curve.start_point)
        pieces.append(f"M{sx*scale+offset[0]:.2f} {sy*scale+offset[1]:.2f}")
        for segment in curve.segments:
            if segment.is_corner:
                ax, ay = _xy(segment.c)
                bx, by = _xy(segment.end_point)
                pieces.append(f"L{ax*scale+offset[0]:.2f} {ay*scale+offset[1]:.2f}")
                pieces.append(f"L{bx*scale+offset[0]:.2f} {by*scale+offset[1]:.2f}")
            else:
                a1, a2 = _xy(segment.c1), _xy(segment.c2)
                bx, by = _xy(segment.end_point)
                pieces.append(
                    f"C{a1[0]*scale+offset[0]:.2f} {a1[1]*scale+offset[1]:.2f} "
                    f"{a2[0]*scale+offset[0]:.2f} {a2[1]*scale+offset[1]:.2f} "
                    f"{bx*scale+offset[0]:.2f} {by*scale+offset[1]:.2f}")
        pieces.append("Z")
    return "".join(pieces)


def _trace(mask):
    bitmap = potrace.Bitmap(mask.astype(bool))
    # Bitmap inverts its input on construction; restore the artwork polarity.
    bitmap.invert()
    return bitmap.trace(turdsize=12, alphamax=1.0, opticurve=1, opttolerance=0.35)


def build(padding=0.10, size=1024):
    image = np.asarray(Image.open(SRC).convert("RGB")).astype(np.int32)
    height, width, _ = image.shape
    colours = np.array(list(PALETTE.values()) + [WHITE])
    distance = ((image[:, :, None, :] - colours[None, None, :, :]) ** 2).sum(axis=3)
    nearest = distance.argmin(axis=2)
    near = distance.min(axis=2) < 38 * 38
    names = list(PALETTE) + ["white"]
    # The capsule is white artwork sitting inside the coloured silhouette;
    # genuine background stays out of every mask.
    artwork = near & (image.mean(axis=2) < 235)
    ys, xs = np.nonzero(artwork)
    box = (xs.min(), ys.min(), xs.max() + 1, ys.max() + 1)
    print("source", width, height, "artwork box", box)
    # Fit the square icon canvas and centre the mark on both axes.
    span_w, span_h = box[2] - box[0], box[3] - box[1]
    scale = (size - 2 * size * padding) / max(span_w, span_h)
    offset = ((size - span_w * scale) / 2 - box[0] * scale,
              (size - span_h * scale) / 2 - box[1] * scale)
    # Flood the background from the frame so the capsule reads as an interior
    # hole and anti-aliased fringe never becomes artwork.
    coloured = near & (nearest != names.index("white"))
    reachable = np.zeros(artwork.shape, bool)
    reachable[0, :] = reachable[-1, :] = True
    reachable[:, 0] = reachable[:, -1] = True
    reachable &= ~coloured
    while True:
        grown = reachable.copy()
        grown[1:, :] |= reachable[:-1, :]
        grown[:-1, :] |= reachable[1:, :]
        grown[:, 1:] |= reachable[:, :-1]
        grown[:, :-1] |= reachable[:, 1:]
        grown &= ~coloured
        if (grown == reachable).all():
            break
        reachable = grown
    interior = ~reachable & ~coloured
    layers = []
    for index, name in enumerate(names):
        if name == "white":
            # The capsule is a hole inside the silhouette. Flood the page
            # background from the border once, then keep bright pixels the
            # flood could not reach: no dilated halo, no global brightness
            # heuristic.
            mask = interior & near & (nearest == index)
        else:
            mask = (nearest == index) & near
        path = _trace(mask.astype(bool))
        fill = "#FFFFFF" if name == "white" else "#%02X%02X%02X" % PALETTE[name]
        geometry = _path_svg(path, scale=scale, offset=offset)
        if geometry:
            layers.append((name, fill, geometry))
            print(name, "curves", len(path), "chars", len(geometry))
    body = "\n".join(f'  <path id="{name}" fill="{fill}" d="{geometry}"/>' for name, fill, geometry in layers)
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}" '
           f'width="{size}" height="{size}">\n{body}\n</svg>\n')
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "pharmenta-mark.svg").write_text(svg)
    return svg


if __name__ == "__main__":
    build()
