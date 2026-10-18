#!/usr/bin/env python3
"""THE algorithm: raster -> designed SVG in one command, with no per-image settings (owner rule, 2026-10-18).
Every owner mark is answered by changing a stage here (or the tool it calls), then `tools/bench.py` checks that no
bench image got worse. Stages, each written to --work so a regression can be traced to one:

  0 flatten  painterly texture flattened (Kuwahara at 2x, radius from the measured noise): edges stay crisp, grain, flecks and blur
             rings go, so every later stage (and the source guard) sees designed regions (bearded-scholar r01)
  1 draft    quantize + vtracer + optimize + recolor (bootstrap.py)
  2 simplify merge (source-guarded) + CurveReduce (simplify.py --tol 1 --leak 12 --src)
  3 seams    shading kept inside its fill and joined to its outline (simplify.py --contain --snap 1.5)

  python3 tools/pipeline.py <slug> <out.svg> [--work dir] [--round N]

--round N writes the next free assets/<slug>/rounds/rNN/aK.svg instead of out.svg, logs the command in plan.md and
scores the round (svgtool eval).
"""
import argparse, shutil, subprocess, sys, tempfile, time
from pathlib import Path

import numpy as np
from PIL import Image

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
from bootstrap import draft, finish

PRESET, QUANTIZE = "fine", 48
NOISE, FLAT = 0.15, 0.05  # Kuwahara radius at 2x = (texture noise - NOISE) / FLAT, at most 3: clean cel art is untouched
SIMPLIFY = ["--tol", "1", "--leak", "12"]
SEAMS = ["--tol", "0", "--speck", "0", "--thin", "0", "--tone", "0:0", "--contain", "--snap", "1.5"]


def noise(im):
    """Texture noise: mean L* distance to the 3x3 median over opaque pixels (hooded-herbalist 0.15, bearded-scholar 0.29)."""
    from scipy.ndimage import median_filter
    from skimage.color import rgb2lab
    a = np.asarray(im).astype(float) / 255; L = rgb2lab(a[..., :3])[..., 0]
    return float(np.abs(L - median_filter(L, 3))[a[..., 3] > 0.98].mean())


def flatten(im, r):
    """Kuwahara filter (each pixel takes the mean of its least-varied quadrant) at 2x, boxed back: flat regions lose
    grain and flecks, soft edges become crisp steps, and lines 1+ px wide survive (a TV denoise blurred them away)."""
    if not r: return im
    from scipy.ndimage import uniform_filter
    a = np.asarray(im.resize((im.width * 2, im.height * 2), Image.LANCZOS)).astype(float) / 255
    rgb, h = a[..., :3], (r + 1) // 2
    L = rgb @ [0.299, 0.587, 0.114]; m = lambda x: uniform_filter(x, r + 1, mode="nearest")
    mean, var = np.stack([m(rgb[..., c]) for c in range(3)], -1), m(L * L) - m(L) ** 2
    out, best = rgb.copy(), np.full(L.shape, np.inf)
    for sy in (-h, h):
        for sx in (-h, h):
            v = np.roll(var, (sy, sx), (0, 1)); pick = v < best
            best[pick] = v[pick]; out[pick] = np.roll(mean, (sy, sx), (0, 1))[pick]
    up = Image.fromarray((np.dstack([out, a[..., 3]]) * 255).round().clip(0, 255).astype(np.uint8))
    return up.resize(im.size, Image.BOX)


def run(slug, out, work):
    work.mkdir(parents=True, exist_ok=True)
    im = Image.open(TOOLS.parent / "assets" / slug / "source.png").convert("RGBA")
    r = int(np.clip(round((noise(im) - NOISE) / FLAT), 0, 3))
    src = work / "0_flat.png"; flatten(im, r).save(src)
    simplify = lambda i, o, args: subprocess.run([sys.executable, TOOLS / "simplify.py", i, o, *args, "--src", src], check=True, capture_output=True, text=True).stdout.strip().splitlines()[-1]
    t = time.time(); log = [f"flatten r{r}"]
    finish(slug, draft(Image.open(src), PRESET, QUANTIZE), work / "1_draft.svg", src); log.append(f"draft {time.time() - t:.0f}s")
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
