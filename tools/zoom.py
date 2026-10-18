#!/usr/bin/env python3
"""Check geometry the way the owner sees it in the viewer: one region, source (nearest) next to each SVG rendered as
vectors at zoom (cropped viewBox), so sub-pixel notches, wobbles and fragments that 1x renders hide are visible.

  python3 tools/zoom.py <slug> x0,y0,x1,y1 <out.png> <a.svg> [b.svg ...] [--px 700]
"""
import argparse, io, re, sys
from pathlib import Path

import resvg_py
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from svgtool import BG, adir

ap = argparse.ArgumentParser()
ap.add_argument("slug"); ap.add_argument("box"); ap.add_argument("out"); ap.add_argument("svgs", nargs="+")
ap.add_argument("--px", type=int, default=700, help="tile height")
a = ap.parse_args()

x0, y0, x1, y1 = map(int, a.box.split(","))
z = max(1, round(a.px / (y1 - y0)))
w, h = (x1 - x0) * z, (y1 - y0) * z
matte = lambda im: Image.alpha_composite(Image.new("RGBA", im.size, BG + (255,)), im).convert("RGB")
tiles = [matte(Image.open(adir(a.slug) / "source.png").convert("RGBA").crop((x0, y0, x1, y1)).resize((w, h), Image.NEAREST))]
for p in a.svgs:
    svg = re.sub(r'viewBox="[^"]*"', f'viewBox="{x0} {y0} {x1 - x0} {y1 - y0}"', Path(p).read_text(), count=1)
    tiles.append(matte(Image.open(io.BytesIO(bytes(resvg_py.svg_to_bytes(svg_string=svg, width=w, height=h)))).convert("RGBA")))
out = Image.new("RGB", ((w + 6) * len(tiles) - 6, h), (255, 255, 255))
for i, t in enumerate(tiles): out.paste(t, (i * (w + 6), 0))
out.save(a.out)
print(f"{a.out}: {len(tiles)} tiles at {z}x")
