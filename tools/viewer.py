#!/usr/bin/env python3
"""Build a self-contained HTML page comparing a round's attempts, drawn live as vectors, with the source raster:
synced zoom, overlay fade, in-game sizes, backdrops, Hide/Focus per attempt (kept in db doc `prefs/rNN`), and a Mark mode where the owner boxes problems with a note.
Publish it with the Artifact tool with capabilities {db: {}, user: {}}; marks land in the artifact db collection
`marks` ({round, attempt, x, y, w, h, note, at, by, status?}) and `tools/marks.py` turns them into crops.

  python3 tools/viewer.py <slug> <round> [a11 a12 ...] [--out path]

Attempts default to the round's top 2 by score. Output defaults to assets/<slug>/rounds/rNN/viewer.html (gitignored).
"""
import argparse, base64, io, json, re
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
ap = argparse.ArgumentParser()
ap.add_argument("slug"); ap.add_argument("round", type=int); ap.add_argument("attempts", nargs="*"); ap.add_argument("--out")
a = ap.parse_args()

d = ROOT / "assets" / a.slug
rd = d / "rounds" / f"r{a.round:02d}"
scores = json.loads((rd / "scores.json").read_text())
keys = a.attempts or sorted(scores, key=lambda k: -scores[k]["score"])[:2]
plan = (rd / "plan.md").read_text() if (rd / "plan.md").exists() else ""

src = Image.open(d / "source.png").convert("RGBA")
def png(img):
    buf = io.BytesIO(); img.save(buf, "PNG", optimize=True)
    return f'<img alt="" src="data:image/png;base64,{base64.b64encode(buf.getvalue()).decode()}"'
def small(h):  # pre-downscaled like Godot's import, not browser-scaled
    return png(src.resize((round(src.width * h / src.height), h), Image.LANCZOS)) + f' style="height:{h}px">'
def svg(k, style=""):
    s = re.sub(r"<\?xml.*?\?>|<metadata\b.*?</metadata>|<!--.*?-->", "", (rd / f"{k}.svg").read_text(), flags=re.S).strip()
    return s.replace("<svg", f'<svg style="{style}"', 1) if style else s
def meta(k):
    return f'score {scores[k]["score"]} · {round(scores[k]["lint"]["bytes"] / 1024)} KB'
def panel(name, info, art, k):
    p, btns = ("", "") if k == "source" else (f' data-p="{k}"', f'<span class="pbtns"><button type="button" data-focus="{k}">Focus</button><button type="button" data-hide="{k}">Hide</button></span>')
    return f'\n    <div class="panel"{p}><header><b>{name}</b><span class="meta">{info}</span>{btns}</header><div class="stage"><div class="art" data-k="{k}">{art}</div></div></div>'
def fig(row, cap, k=None):
    return f'\n      <figure{f" data-p={chr(34)}{k}{chr(34)}" if k else ""}><div class="row">{row}</div><figcaption>{cap} · 64 / 128 px</figcaption></figure>'

src_img = png(src) + ">"
title = a.slug.replace("-", " ").title()
side = panel("Original raster", f"PNG · {src.width}×{src.height}", src_img, "source") + "".join(panel(k, meta(k), svg(k), k) for k in keys) + "\n  "
obtns = "".join(f'<button data-ov="{k}" aria-pressed="{str(i == 0).lower()}">{k}</button>' for i, k in enumerate(keys))
overs = "".join(f'<div class="over" id="ov-{k}"{"" if i == 0 else " hidden"}>{svg(k)}</div>' for i, k in enumerate(keys))
game = fig(small(64) + small(128), "original") + "".join(
    fig(svg(k, "height:64px;width:auto") + svg(k, "height:128px;width:auto"), k, k) for k in keys) + "\n    "

html = (ROOT / "tools" / "viewer.html").read_text()
for ph, v in {"__TITLE__": title, "__SLUG__": a.slug, "__ROUND__": str(a.round), "__W__": str(src.width), "__H__": str(src.height), "__SIDE__": side, "__OBTNS__": obtns,
              "__SRC__": src_img, "__OVERS__": overs, "__GAME__": game}.items():
    html = html.replace(ph, v)
out = Path(a.out) if a.out else rd / "viewer.html"
out.write_text(html)
print(f"{out} ({len(html) // 1024} KB): {', '.join(keys)}")
