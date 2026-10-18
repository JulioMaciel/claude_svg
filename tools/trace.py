#!/usr/bin/env python3
"""Trace a masked part of an asset's source into SVG path data, for detail layers that are impractical by hand
(curly hair lines, fur, foliage). Prints one <path> element in source pixel coordinates.

  python3 tools/trace.py <slug> --expr "lum < 15" --box 20,50,160,480 --box 335,50,480,480 [--fill #0b0706]

--expr is evaluated with numpy arrays r, g, b, a, lum (0-255) and h (0-360), s, v (0-1). --edge N drops pixels
within N px of the transparent border (keeps silhouette outlines out). --tol is the polygon simplification tolerance.
--levels T1,T2 (ascending lum) re-adds shading the quantizer flattened: one nested spline layer per band (lum < T),
each filled with the source median of its band; --base also emits the whole mask. --fill-holes closes the mask first
(e.g. a leaf traced from its light pixels, with veins as a darker level). --fit TOL makes one clean designed shape
per region instead (--seed x,y picks the components to keep, --erode N an inner fill, --fill auto the median colour) (sub-pixel contour, real corners pinned, CurveReduce; works with --levels too).
--mirror X|auto makes a --fit shape exactly symmetric (mask averaged with its mirror image, one half fitted and reflected).
"""
import argparse, sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import binary_dilation, binary_erosion, binary_fill_holes, binary_opening, gaussian_filter, label
from skimage.color import rgb2hsv
from skimage.measure import approximate_polygon, find_contours

from optimize import parse, relative

ap = argparse.ArgumentParser()
ap.add_argument("slug"); ap.add_argument("--expr", required=True)
ap.add_argument("--box", action="append", default=[], help="x0,y0,x1,y1 region to keep (repeatable; default whole image)")
ap.add_argument("--not-box", action="append", default=[], help="x0,y0,x1,y1 region to drop (repeatable)")
ap.add_argument("--edge", type=int, default=0); ap.add_argument("--tol", type=float, default=1.2)
ap.add_argument("--min-area", type=int, default=12); ap.add_argument("--fill", default="#000")
ap.add_argument("--spline", action="store_true", help="trace the mask with vtracer curves instead of polygons (smoother lock edges)")
ap.add_argument("--fill-holes", action="store_true"); ap.add_argument("--levels"); ap.add_argument("--base", action="store_true")
ap.add_argument("--sigma", type=float, default=1.5, help="lum smoothing for --levels"); ap.add_argument("--id")
ap.add_argument("--open", type=int, default=1, help="opening iterations before tracing; 0 keeps 1 px lines (veins)")
ap.add_argument("--near", help="keep only pixels within --near-px of this expr's mask (an outline around one part, no box cuts)")
ap.add_argument("--near-px", type=int, default=4)
ap.add_argument("--upscale", type=int, default=1, help="trace splines at Nx (smooth-resampled mask) so 1-2 px veins survive")
ap.add_argument("--fit", type=float, metavar="TOL", help="designed shapes: sub-pixel contours + corner pins + CurveReduce at TOL px (simplify.fit_mask)")
ap.add_argument("--fit-sigma", type=float, default=0.7, help="mask blur before --fit contours (0 = raw pixel edges)")
ap.add_argument("--seed", action="append", default=[], help="x,y: keep only the mask components containing these points (repeatable)")
ap.add_argument("--erode", type=int, default=0, help="shrink the final mask N px (inner fill of an outlined feature)")
ap.add_argument("--smooth", action="append", default=[], help="x,y: no corner within 4 px of this point (a rounded end the mask squares off; --fit)")
ap.add_argument("--mirror", help="X or auto: make the --fit shape exactly mirror-symmetric about x = X (auto: the source's best axis in --box)")
a = ap.parse_args()

src = np.asarray(Image.open(Path(__file__).resolve().parent.parent / "assets" / a.slug / "source.png").convert("RGBA")).astype(float)
r, g, b, al = src[..., 0], src[..., 1], src[..., 2], src[..., 3]
lum = 0.299 * r + 0.587 * g + 0.114 * b
h, s, v = np.moveaxis(rgb2hsv(src[..., :3] / 255), -1, 0); h = h * 360
env = {"r": r, "g": g, "b": b, "a": al, "lum": lum, "h": h, "s": s, "v": v}
m = eval(a.expr, {"np": np}, env) & (al > 127)
box = lambda s: tuple(int(v) for v in s.split(","))
if a.box:
    keep = np.zeros_like(m)
    for x0, y0, x1, y1 in map(box, a.box): keep[y0:y1, x0:x1] = True
    m &= keep
for x0, y0, x1, y1 in map(box, a.not_box): m[y0:y1, x0:x1] = False
if a.edge: m &= binary_erosion(al > 127, iterations=a.edge)
if a.near: m &= binary_dilation(eval(a.near, {"np": np}, env) & (al > 127) & (keep if a.box else True), iterations=a.near_px)
if a.seed:
    lab, _ = label(m)
    m = np.isin(lab, [lab[y, x] for x, y in (map(int, p.split(",")) for p in a.seed) if lab[y, x]])
if a.fill_holes: m = binary_fill_holes(m)
if a.erode: m = binary_erosion(m, iterations=a.erode)


def clean(m):
    lab, n = label(binary_opening(m, iterations=a.open) if a.open else m)
    return np.isin(lab, np.nonzero(np.bincount(lab.ravel()) >= a.min_area)[0][1:])


def spline(m, fill):
    import io, re, vtracer
    up = a.upscale
    img = Image.fromarray(np.where(m, 0, 255).astype(np.uint8))
    if up > 1: img = img.resize((img.width * up, img.height * up), Image.BILINEAR).point(lambda x: 0 if x < 128 else 255)
    buf = io.BytesIO(); img.save(buf, "PNG")
    svg = vtracer.convert_raw_image_to_svg(buf.getvalue(), img_format="png", colormode="binary", mode="spline",
                                           filter_speckle=4, corner_threshold=60, length_threshold=4.0, splice_threshold=45, path_precision=1)
    d = ""
    for attrs in re.findall(r"<path\b([^>]*)/>", svg):  # bake translate, integer relative coords (as optimize.py)
        tx = re.search(r"translate\(([-\d.]+)[ ,]+([-\d.]+)\)", attrs)
        d += relative(parse(re.search(r'\bd="([^"]*)"', attrs).group(1), *(map(float, tx.groups()) if tx else (0, 0))))
    return (f'<path fill="{fill}" d="{d}"' + (f' transform="scale({1 / up:g})"' if up > 1 else "") + "/>") if d else ""


def poly(m, fill):
    parts = []
    for c in find_contours(np.pad(m, 1).astype(float), 0.5):
        p = approximate_polygon(c, a.tol) - 1
        if len(p) < 4: continue
        pts = np.rint(p[:-1, ::-1]).astype(int)  # (x, y), relative after the first point to keep files small
        parts.append(f"M{pts[0][0]} {pts[0][1]}l" + " ".join(f"{dx} {dy}" for dx, dy in np.diff(pts, axis=0)) + "z")
    return f'<path d="{"".join(parts)}" fill="{fill}" fill-rule="evenodd"/>'


def fitted(m, fill):
    from simplify import emit, fit_mask, fit_sym, mirror_field
    subs = fit_mask(m, a.fit, a.fit_sigma, a.min_area, smooth=[np.array(list(map(float, q.split(",")))) for q in a.smooth]) if a.mirror is None else \
        fit_sym(mirror_field(m, a.mirror), a.mirror, a.fit, a.fit_sigma, a.min_area)
    return f'<path fill="{fill}" fill-rule="evenodd" d="{emit(subs, 1)}"/>' if subs else ""


if a.mirror is not None:
    from simplify import axis_of
    a.mirror = axis_of(src[..., :3], box(a.box[0])) if a.mirror == "auto" else float(a.mirror)
    print(f"mirror axis x={a.mirror:g}", file=sys.stderr)
if a.fill == "auto": a.fill = "#%02x%02x%02x" % tuple(int(c) for c in np.median(src[m][:, :3], axis=0))
trace = fitted if a.fit else spline if a.spline or a.levels else poly
hexc = lambda sel: "#%02x%02x%02x" % tuple(int(c) for c in np.median(src[sel][:, :3], axis=0))
if a.levels:  # nested bands, lightest first so darker ones stack on top without seams
    w = m.astype(float)
    L = gaussian_filter(np.where(m, lum, 0), a.sigma) / np.maximum(gaussian_filter(w, a.sigma), 1e-3)
    ts = [float(t) for t in a.levels.split(",")]
    out = [(fitted if a.fit else spline)(clean(m), a.fill if a.fill != "#000" else hexc(m & (L >= ts[-1])))] if a.base else []
    for i in range(len(ts) - 1, -1, -1):
        band = m & (L < ts[i]) & (L >= (ts[i - 1] if i else -1))
        layer = clean(m & (L < ts[i]))
        if layer.any() and band.any(): out.append((fitted if a.fit else spline)(layer, hexc(band)))
    body = "".join(out)
else:
    body = trace(clean(m), a.fill)
print(f'<g id="{a.id}">{body}</g>' if a.id else body)
