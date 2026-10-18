#!/usr/bin/env python3
"""Shrink a traced SVG without changing its look: bake translates, round to integer coords, switch to relative
commands, drop speck paths, merge z-adjacent paths of the same fill, optionally snap near-identical fills together.

  python3 tools/optimize.py <in.svg> <out.svg> [--min-area 16] [--snap 6]

--snap D merges fills closer than D (RGB max-channel distance) into their area-weighted mean, then merges again.
"""
import argparse, re
from pathlib import Path

import numpy as np

TOK = re.compile(r"[MLCZmlcz]|-?\d*\.?\d+(?:e-?\d+)?")
ARGS = {"M": 2, "L": 2, "C": 6, "Z": 0}


def parse(d, dx, dy):
    """Absolute M/L/C/Z path data -> [(cmd, [x, y, ...])] with the translate baked in."""
    out, cmd, toks = [], None, TOK.findall(d)
    i = 0
    while i < len(toks):
        t = toks[i]
        if t.isalpha():
            cmd = t.upper(); assert t.isupper(), f"relative command {t} not supported"; i += 1
            if cmd == "Z": out.append(("Z", [])); continue
        n = ARGS[cmd]
        v = [float(x) for x in toks[i:i + n]]; i += n
        out.append((cmd, [c + (dx if k % 2 == 0 else dy) for k, c in enumerate(v)]))
        if cmd == "M": cmd = "L"
    return out


def fmt(nums):
    return re.sub(r" (?=-)", "", " ".join(str(int(n)) for n in nums))


def relative(segs):
    """Round absolute coords to ints, then emit relative commands (differences of rounded values: no drift)."""
    s, cur, start, last = [], (0, 0), (0, 0), None
    for cmd, v in segs:
        if cmd == "Z":
            s.append("z"); cur = start; last = None; continue
        p = [round(c) for c in v]
        if cmd == "M":
            s.append(("M" if not s else "m") + fmt([p[0], p[1]] if not s else [p[0] - cur[0], p[1] - cur[1]]))
            cur = start = (p[0], p[1]); last = "l" if len(s) > 1 else None; continue  # pairs after M are absolute
        rel = [c - cur[k % 2] for k, c in enumerate(p)]
        if cmd == "L" and rel == [0, 0]: continue
        letter = cmd.lower()
        s.append(("" if last == letter else letter) + (" " if last == letter and not fmt(rel).startswith("-") else "") + fmt(rel))
        cur = (p[-2], p[-1]); last = letter
    return "".join(s)


def bbox_area(segs):
    pts = np.array([v[k:k + 2] for _, v in segs for k in range(0, len(v), 2)] or [[0, 0]])
    return float(np.prod(pts.max(0) - pts.min(0)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src"); ap.add_argument("dst")
    ap.add_argument("--min-area", type=float, default=16); ap.add_argument("--snap", type=int, default=0)
    a = ap.parse_args()

    text = Path(a.src).read_text()
    head = re.search(r"<svg[^>]*>", text).group(0)
    paths = []
    for m in re.finditer(r"<path\b([^>]*)/>", text):
        attrs = dict(re.findall(r'([\w-]+)="([^"]*)"', m.group(1)))
        tx = re.search(r"translate\(([-\d.]+)[ ,]+([-\d.]+)\)", attrs.get("transform", ""))
        segs = parse(attrs["d"], *(map(float, tx.groups()) if tx else (0, 0)))
        if bbox_area(segs) >= a.min_area:
            paths.append([attrs.get("fill", "#000").lower(), segs, bbox_area(segs)])

    if a.snap:
        rgb = lambda h: np.array([int(h[i:i + 2], 16) for i in (1, 3, 5)], float)
        fills = {}
        for f, _, area in paths: fills[f] = fills.get(f, 0) + area
        groups = []  # [[sum_rgb*area, area, members]]
        for f, area in sorted(fills.items(), key=lambda kv: -kv[1]):
            c = rgb(f)
            g = next((g for g in groups if np.abs(g[0] / g[1] - c).max() < a.snap), None)
            if g: g[0] += c * area; g[1] += area; g[2].append(f)
            else: groups.append([c * area, area, [f]])
        remap = {f: "#%02x%02x%02x" % tuple(np.rint(g[0] / g[1]).astype(int)) for g in groups for f in g[2]}
        for p in paths: p[0] = remap[p[0]]

    merged = []
    for f, segs, _ in paths:
        if merged and merged[-1][0] == f: merged[-1][1].append(segs)
        else: merged.append([f, [segs]])
    body = "\n".join(f'<path fill="{f}" d="{"".join(relative(s) for s in segsets)}"/>' for f, segsets in merged)
    Path(a.dst).write_text(f"{head}\n{body}\n</svg>\n")
    print(f"{len(paths)} paths -> {len(merged)} elements, {len(set(p[0] for p in paths))} fills, {Path(a.dst).stat().st_size} B")


if __name__ == "__main__":
    main()
