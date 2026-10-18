#!/usr/bin/env python3
"""Regression bench for THE algorithm (tools/pipeline.py): rerun it on every bench image, score + audit each result,
compare with bench/baseline.json. A change to the algorithm is kept only if no image regresses.

  python3 tools/bench.py [slug ...] [--update] [--out dir] [--jobs 4]

Bench images = bench/set.txt (one slug per line; default: every asset with a source.png). Regression = score down
more than 0.2, or more than 5 extra+lost+asym+box audit findings (the gap list is noisy, reported only).
--update writes the new numbers as the baseline (do it when a change is accepted). Exit 1 on any regression.
"""
import argparse, json, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent
sys.path.insert(0, str(TOOLS))
from svgtool import render, score

KINDS = ("gap", "extra", "lost", "asym", "box")
HARD = ("extra", "lost", "asym", "box")


def one(slug, out):
    w = out / slug; w.mkdir(parents=True, exist_ok=True)
    svg = w / "result.svg"
    subprocess.run([sys.executable, TOOLS / "pipeline.py", slug, svg, "--work", w], check=True, capture_output=True)
    src = Image.open(ROOT / "assets" / slug / "source.png").convert("RGBA")
    s, _ = score(src, render(svg, *src.size))
    subprocess.run([sys.executable, TOOLS / "audit.py", slug, svg, "--json", w / "audit.json", "--out", w / "audit.png"], check=True, capture_output=True)
    found = json.loads((w / "audit.json").read_text())
    return slug, {"score": s["score"], "bytes": svg.stat().st_size, **{k: sum(f["kind"] == k for f in found) for k in KINDS}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("slugs", nargs="*"); ap.add_argument("--update", action="store_true")
    ap.add_argument("--out", default="/tmp/bench"); ap.add_argument("--jobs", type=int, default=4)
    a = ap.parse_args()
    lst = ROOT / "bench" / "set.txt"
    slugs = a.slugs or ([s.strip() for s in lst.read_text().splitlines() if s.strip() and not s.startswith("#")] if lst.exists()
                        else sorted(p.parent.name for p in (ROOT / "assets").glob("*/source.png")))
    base_p = ROOT / "bench" / "baseline.json"
    base = json.loads(base_p.read_text()) if base_p.exists() else {}
    with ThreadPoolExecutor(a.jobs) as ex: res = dict(ex.map(lambda s: one(s, Path(a.out)), slugs))
    bad = []
    for slug, r in res.items():
        b = base.get(slug)
        hard = sum(r[k] for k in HARD)
        if b:
            ds, dh = r["score"] - b["score"], hard - sum(b[k] for k in HARD)
            flag = ds < -0.2 or dh > 5
            if flag: bad.append(slug)
            print(f"{'REGRESSED' if flag else 'ok':9s} {slug}: score {r['score']} ({ds:+.1f}), findings {hard} ({dh:+d}; "
                  + ", ".join(f"{k} {r[k]} ({r[k] - b[k]:+d})" for k in KINDS) + f"), {r['bytes']} B ({r['bytes'] - b['bytes']:+d})")
        else:
            print(f"{'new':9s} {slug}: score {r['score']}, findings {hard} (" + ", ".join(f"{k} {r[k]}" for k in KINDS) + f"), {r['bytes']} B")
        print(f"          {Path(a.out) / slug}/  (result.svg, audit.png, stage SVGs)")
    if a.update:
        base.update(res); base_p.parent.mkdir(exist_ok=True); base_p.write_text(json.dumps(base, indent=1) + "\n"); print(f"baseline updated: {base_p}")
    sys.exit(1 if bad and not a.update else 0)


if __name__ == "__main__":
    main()
