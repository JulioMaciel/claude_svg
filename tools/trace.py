#!/usr/bin/env python3
"""Trace a masked part of an asset's source into SVG path data, for detail layers that are impractical by hand
(curly hair lines, fur, foliage). Prints one <path> element in source pixel coordinates.

  python3 tools/trace.py <slug> --expr "lum < 15" --box 20,50,160,480 --box 335,50,480,480 [--fill #0b0706]

--expr is evaluated with numpy arrays r, g, b, a, lum (0-255). --edge N drops pixels within N px of the
transparent border (keeps silhouette outlines out). --tol is the polygon simplification tolerance in px.
"""
import argparse
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import binary_erosion, binary_opening, label
from skimage.measure import approximate_polygon, find_contours

ap = argparse.ArgumentParser()
ap.add_argument("slug"); ap.add_argument("--expr", required=True)
ap.add_argument("--box", action="append", default=[], help="x0,y0,x1,y1 region to keep (repeatable; default whole image)")
ap.add_argument("--not-box", action="append", default=[], help="x0,y0,x1,y1 region to drop (repeatable)")
ap.add_argument("--edge", type=int, default=0); ap.add_argument("--tol", type=float, default=1.2)
ap.add_argument("--min-area", type=int, default=12); ap.add_argument("--fill", default="#000")
ap.add_argument("--spline", action="store_true", help="trace the mask with vtracer curves instead of polygons (smoother lock edges)")
a = ap.parse_args()

src = np.asarray(Image.open(Path(__file__).resolve().parent.parent / "assets" / a.slug / "source.png").convert("RGBA")).astype(float)
r, g, b, al = src[..., 0], src[..., 1], src[..., 2], src[..., 3]
lum = 0.299 * r + 0.587 * g + 0.114 * b
m = eval(a.expr, {"np": np}, {"r": r, "g": g, "b": b, "a": al, "lum": lum}) & (al > 127)
box = lambda s: tuple(int(v) for v in s.split(","))
if a.box:
    keep = np.zeros_like(m)
    for x0, y0, x1, y1 in map(box, a.box): keep[y0:y1, x0:x1] = True
    m &= keep
for x0, y0, x1, y1 in map(box, a.not_box): m[y0:y1, x0:x1] = False
if a.edge: m &= binary_erosion(al > 127, iterations=a.edge)
m = binary_opening(m)
lab, n = label(m)
sizes = np.bincount(lab.ravel())
m = np.isin(lab, np.nonzero(sizes >= a.min_area)[0][1:])

if a.spline:
    import io, re, vtracer
    buf = io.BytesIO(); Image.fromarray(np.where(m, 0, 255).astype(np.uint8)).save(buf, "PNG")
    svg = vtracer.convert_raw_image_to_svg(buf.getvalue(), img_format="png", colormode="binary", mode="spline",
                                           filter_speckle=4, corner_threshold=60, length_threshold=4.0, splice_threshold=45, path_precision=1)
    print(f'<g fill="{a.fill}">' + "".join(re.findall(r"<path\b[^>]*/>", svg)).replace('fill="#000000"', "") + "</g>")
    raise SystemExit
parts = []
for c in find_contours(np.pad(m, 1).astype(float), 0.5):
    poly = approximate_polygon(c, a.tol) - 1
    if len(poly) < 4: continue
    pts = np.rint(poly[:-1, ::-1]).astype(int)  # (x, y), relative after the first point to keep files small
    rel = " ".join(f"{dx} {dy}" for dx, dy in np.diff(pts, axis=0))
    parts.append(f"M{pts[0][0]} {pts[0][1]}l{rel}z")
print(f'<path d="{"".join(parts)}" fill="{a.fill}" fill-rule="evenodd"/>')
