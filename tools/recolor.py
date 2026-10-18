#!/usr/bin/env python3
"""Correct each path's fill from the source: the new fill is the median source color over the pixels where that
path is actually visible (its own coverage minus everything stacked above it). Fixes colors lost by quantizing
before tracing (small accents merged into a big neighbour, e.g. a grey pendant turned skin-tone).

  python3 tools/recolor.py <slug> <in.svg> <out.svg> [--min-px 20] [--max-shift 255]
"""
import argparse, io, re
from pathlib import Path

import numpy as np
import resvg_py
from PIL import Image

ap = argparse.ArgumentParser()
ap.add_argument("slug"); ap.add_argument("src"); ap.add_argument("dst")
ap.add_argument("--min-px", type=int, default=20)
ap.add_argument("--source", help="raster to sample (default: the asset's source.png); the pipeline passes its working-scale copy")
ap.add_argument("--max-shift", type=int, default=255, help="skip changes larger than this (RGB max-channel)")
a = ap.parse_args()

source = np.asarray(Image.open(a.source or Path(__file__).resolve().parent.parent / "assets" / a.slug / "source.png").convert("RGB")).astype(int)
h, w = source.shape[:2]
text = Path(a.src).read_text()
head = re.search(r"<svg[^>]*>", text).group(0)
paths = list(re.finditer(r'<path\b[^>]*/>', text))


def coverage(el):
    png = bytes(resvg_py.svg_to_bytes(svg_string=f"{head}{el}</svg>", width=w, height=h))
    return np.asarray(Image.open(io.BytesIO(png)).convert("RGBA"))[..., 3]


covered = np.zeros((h, w), bool)
new = [None] * len(paths)
changed = 0
for i in range(len(paths) - 1, -1, -1):  # top of the stack first
    el = paths[i].group(0)
    cov = coverage(el)
    vis = (cov > 200) & ~covered
    covered |= cov > 50
    fill = re.search(r'fill="(#[0-9a-fA-F]{6})"', el).group(1)
    if vis.sum() >= a.min_px:
        med = np.median(source[vis], axis=0).astype(int)
        old = np.array([int(fill[k:k + 2], 16) for k in (1, 3, 5)])
        if 0 < np.abs(med - old).max() <= a.max_shift:
            el = el.replace(f'fill="{fill}"', 'fill="#%02x%02x%02x"' % tuple(med)); changed += 1
    new[i] = el
Path(a.dst).write_text(head + "\n" + "\n".join(new) + "\n</svg>\n")
print(f"recolored {changed}/{len(paths)} paths")
