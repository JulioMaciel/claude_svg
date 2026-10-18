#!/usr/bin/env python3
"""Turn the owner's viewer marks into evidence: one crop per mark (source | marked attempt, box drawn on both) plus a
log entry in history.md and asset.json. The source is upscaled nearest; the attempt is rendered as VECTORS at the
zoom, like the viewer the owner marks in: sub-pixel notches and wobbles invisible at 1x show up there.

  python3 tools/marks.py <slug> <round> <marks dir or json files...> [--zoom 4] [--check rNN/aK ...]

Read marks with ArtifactData `list` of collection `marks` on the asset's viewer URL (asset.json "viewer"), passing
`out_dir`; point this tool at that directory. Crops land in rounds/rNN/marks/mK.png; read each one before fixing.
--check r04/a2 adds later attempts as extra columns and writes rounds/r04/marks/rNN-mK.png instead (before/after
evidence for a fix; asset.json and history are left alone).
"""
import argparse, io, json, re, sys
from pathlib import Path

import resvg_py
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
from svgtool import BG, adir, load, log, now, rdir, save

ap = argparse.ArgumentParser()
ap.add_argument("slug"); ap.add_argument("round", type=int); ap.add_argument("paths", nargs="+")
ap.add_argument("--zoom", type=int, default=4); ap.add_argument("--check", nargs="+", default=[])
a = ap.parse_args()

d = adir(a.slug); r = rdir(d, a.round)
files = [f for p in map(Path, a.paths) for f in (sorted(p.rglob("*.json")) if p.is_dir() else [p])]
marks = []
for f in files:
    doc = json.loads(f.read_text())
    m = doc.get("data", doc) if isinstance(doc.get("data"), dict) else doc
    if all(k in m for k in ("x", "y", "w", "h")) and int(m.get("round", a.round)) == a.round:
        marks.append({"id": doc.get("id", f.stem), **{k: m.get(k) for k in ("attempt", "x", "y", "w", "h", "note", "at", "status")}})
marks.sort(key=lambda m: str(m["at"]))
if not marks: sys.exit(f"no round {a.round} marks in {a.paths}")

src = Image.open(d / "source.png").convert("RGBA")
W, H = src.size
def matte(img):
    bg = Image.new("RGBA", img.size, BG + (255,)); bg.alpha_composite(img); return bg.convert("RGB")
def attempt(svg_path, box, z):
    x0, y0, x1, y1 = box
    svg = re.sub(r'viewBox="[^"]*"', f'viewBox="{x0} {y0} {x1 - x0} {y1 - y0}"', svg_path.read_text(), count=1)
    return matte(Image.open(io.BytesIO(bytes(resvg_py.svg_to_bytes(svg_string=svg, width=(x1 - x0) * z, height=(y1 - y0) * z)))).convert("RGBA"))

checks = [d / "rounds" / f"{c.split('/')[0]}" / f"{c.split('/')[1]}.svg" for c in a.check]
out = (checks[0].parent if checks else r) / "marks"; out.mkdir(exist_ok=True)
s, lines = matte(src), []
for i, m in enumerate(marks, 1):
    k = m["attempt"] if (r / f"{m['attempt']}.svg").exists() else None
    pad = max(12, max(m["w"], m["h"]) // 2)
    box = (max(0, m["x"] - pad), max(0, m["y"] - pad), min(W, m["x"] + m["w"] + pad), min(H, m["y"] + m["h"] + pad))
    z = max(1, min(a.zoom, 480 // max(box[2] - box[0], box[3] - box[1], 1)))
    tiles = []
    for img in [s.crop(box).resize(((box[2] - box[0]) * z, (box[3] - box[1]) * z), Image.NEAREST)] + [attempt(p, box, z) for p in ([r / f"{k}.svg"] if k else []) + checks]:
        t = img
        x0, y0 = (m["x"] - box[0]) * z, (m["y"] - box[1]) * z
        ImageDraw.Draw(t).rectangle((x0, y0, x0 + m["w"] * z, y0 + m["h"] * z), outline=(255, 43, 214), width=2)
        tiles.append(t)
    sheet = Image.new("RGB", (sum(t.width for t in tiles) + 8 * (len(tiles) - 1), tiles[0].height), (255, 255, 255))
    x = 0
    for t in tiles: sheet.paste(t, (x, 0)); x += t.width + 8
    sheet.save(out / (f"r{a.round:02d}-m{i}.png" if checks else f"m{i}.png"))
    lines.append(f"- m{i} on {m['attempt']} at {m['x']},{m['y']} {m['w']}x{m['h']}: {m['note']}" + (f" [{m['status']}]" if m.get("status") else ""))
    print(f"{out / (f'r{a.round:02d}-m{i}.png' if checks else f'm{i}.png')}  {lines[-1][2:]}")
if checks: sys.exit()

meta = load(d)
entry = next((x for x in meta["rounds"] if x["round"] == a.round), None)
if entry is not None:
    entry["marks"] = marks; save(d, meta)
log(d, f"**Owner marks on round {a.round}** (read {now()}, crops in rounds/r{a.round:02d}/marks/)\n\n" + "\n".join(lines))
