#!/usr/bin/env python3
"""THE algorithm: raster -> designed SVG in one command, with no per-image settings (owner rule, 2026-10-18).
Every owner mark is answered by changing a stage here (or the tool it calls), then `tools/bench.py` checks that no
bench image got worse. Stages, each written to --work so a regression can be traced to one:

  1 draft    quantize + vtracer + optimize + recolor (bootstrap.py)
  2 simplify merge (source-guarded) + CurveReduce (simplify.py --tol 1 --leak 12 --src)
  3 seams    shading kept inside its fill and joined to its outline (simplify.py --contain --snap 1.5)

  python3 tools/pipeline.py <slug> <out.svg> [--work dir] [--round N]

--round N writes the next free assets/<slug>/rounds/rNN/aK.svg instead of out.svg, logs the command in plan.md and
scores the round (svgtool eval).
"""
import argparse, shutil, subprocess, sys, tempfile, time
from pathlib import Path

from PIL import Image

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
from bootstrap import draft, finish

PRESET, QUANTIZE = "fine", 48
SIMPLIFY = ["--tol", "1", "--leak", "12"]
SEAMS = ["--tol", "0", "--speck", "0", "--thin", "0", "--tone", "0:0", "--contain", "--snap", "1.5"]


def run(slug, out, work):
    work.mkdir(parents=True, exist_ok=True)
    src = TOOLS.parent / "assets" / slug / "source.png"
    simplify = lambda i, o, args: subprocess.run([sys.executable, TOOLS / "simplify.py", i, o, *args, "--src", src], check=True, capture_output=True, text=True).stdout.strip().splitlines()[-1]
    t = time.time(); log = []
    finish(slug, draft(Image.open(src).convert("RGBA"), PRESET, QUANTIZE), work / "1_draft.svg"); log.append(f"draft {time.time() - t:.0f}s")
    log.append("simplify " + simplify(work / "1_draft.svg", work / "2_simplify.svg", SIMPLIFY))
    log.append("seams " + simplify(work / "2_simplify.svg", work / "3_seams.svg", SEAMS))
    shutil.copy(work / "3_seams.svg", out)
    return log


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("slug"); ap.add_argument("out", nargs="?")
    ap.add_argument("--work"); ap.add_argument("--round", type=int)
    a = ap.parse_args()
    if a.round:
        r = TOOLS.parent / "assets" / a.slug / "rounds" / f"r{a.round:02d}"; r.mkdir(parents=True, exist_ok=True)
        out = r / f"a{max([int(p.stem[1:]) for p in r.glob('a*.svg')] or [0]) + 1}.svg"
    elif a.out: out = Path(a.out)
    else: ap.error("give out.svg or --round N")
    work = Path(a.work) if a.work else Path(tempfile.mkdtemp(prefix=f"pipe-{a.slug}-"))
    log = run(a.slug, out, work)
    print("\n".join(log) + f"\n-> {out} (stages in {work})")
    if a.round:
        with (out.parent / "plan.md").open("a") as f: f.write(f"- {out.stem}: `python3 tools/pipeline.py {a.slug} --round {a.round}` (no per-image settings).\n")
        subprocess.run([sys.executable, TOOLS / "svgtool.py", "eval", a.slug, str(a.round)], check=True, capture_output=True)


if __name__ == "__main__":
    main()
