#!/usr/bin/env python3
"""Build an attempt from a base SVG plus patch layers (trace.py output or hand-written snippets).

  python3 tools/compose.py <base.svg> <out.svg> [--insert N:patch.txt ...] [--append patch.txt ...] [--drop N ...] [--list]

--insert puts a patch after the base's Nth top-level shape (0-based), so later shapes (hair, outlines) still
cover its edges; --append draws it on top; --drop N leaves out shape N (a group being replaced). --list prints the base's top-level shapes (index, fill, size) and exits.
"""
import argparse, re
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("base"); ap.add_argument("out", nargs="?")
ap.add_argument("--insert", action="append", default=[]); ap.add_argument("--append", action="append", default=[])
ap.add_argument("--drop", action="append", default=[], type=int, help="leave out the base's Nth top-level shape (repeatable)")
ap.add_argument("--list", action="store_true")
a = ap.parse_args()

s = re.sub(r"<metadata\b.*?</metadata>", "", Path(a.base).read_text(), flags=re.S)
head, body = re.match(r"(.*?<svg\b[^>]*>)(.*)</svg>", s, flags=re.S).groups()
items, depth, start = [], 0, 0
for t in re.finditer(r"<(/?)(\w+)\b[^>]*?(/?)>", body):  # top-level elements, nested <g> kept whole
    if not t.group(1) and not depth: start = t.start()
    depth += 0 if t.group(3) else (-1 if t.group(1) else 1)
    if not depth: items.append(body[start:t.end()])
if a.list:
    for i, it in enumerate(items):
        f = re.search(r'fill="([^"]+)"', it); i_d = re.search(r'id="([^"]+)"', it)
        print(i, f.group(1) if f else "-", len(it), i_d.group(1) if i_d else "")
    raise SystemExit
after = {}
for spec in a.insert:
    n, p = spec.split(":", 1); after.setdefault(int(n), []).append(Path(p).read_text().strip())
out = []
for i, it in enumerate(items):
    if i not in a.drop: out.append(it)
    out += after.get(i, [])
out += [Path(p).read_text().strip() for p in a.append]
Path(a.out).write_text(head + "\n" + "\n".join(out) + "\n</svg>\n")
print(f"{a.out}: {len(items)} base shapes, {sum(map(len, after.values())) + len(a.append)} patches")
