#!/usr/bin/env python3
"""Bootstrap round drafts with vtracer (open-source raster->SVG tracer), one attempt per preset.

  python3 tools/bootstrap.py <slug> <round> [--preset fine lean] [--quantize K] [--raw]

Pipeline per preset: quantize the source to K colors (median cut + k-means; removes anti-alias noise) ->
vtracer -> tools/optimize.py (integer relative coords, merged fills) -> tools/recolor.py (fills re-sampled from
the source, restoring small accents the quantizer merged away). --raw stops after vtracer.
Each preset writes the next free rounds/rNN/aK.svg and a plan.md line. Run `svgtool.py eval` afterwards.
On hooded-herbalist: fine = 95.7 / 49 KB, lean = 95.5 / 34 KB (hand-built attempts topped out near 70).
"""
import argparse, io, re, subprocess, sys, tempfile
from pathlib import Path

import vtracer
from PIL import Image

PRESETS = {
    "detail":   dict(filter_speckle=2, color_precision=7, layer_difference=8,  corner_threshold=60, length_threshold=3.5, splice_threshold=45, path_precision=1),
    "balanced": dict(filter_speckle=4, color_precision=6, layer_difference=16, corner_threshold=60, length_threshold=4.0, splice_threshold=45, path_precision=1),
    "clean":    dict(filter_speckle=8, color_precision=5, layer_difference=24, corner_threshold=70, length_threshold=5.0, splice_threshold=45, path_precision=1),
    "fine":     dict(filter_speckle=3, color_precision=6, layer_difference=8,  corner_threshold=60, length_threshold=4.0, splice_threshold=45, path_precision=1),
    "lean":     dict(filter_speckle=6, color_precision=6, layer_difference=8,  corner_threshold=60, length_threshold=5.0, splice_threshold=45, path_precision=1),
}
TOOLS = Path(__file__).resolve().parent

def draft(src, preset="fine", quantize=48):
    """vtracer draft of an RGBA source: quantize (median cut + k-means), trace stacked splines. Returns SVG text."""
    if quantize:
        alpha = src.getchannel("A")
        src = src.convert("RGB").quantize(quantize, method=Image.Quantize.MEDIANCUT, kmeans=8).convert("RGBA")
        src.putalpha(alpha.point(lambda v: 255 if v > 127 else 0))
    buf = io.BytesIO(); src.save(buf, "PNG")
    svg = vtracer.convert_raw_image_to_svg(buf.getvalue(), img_format="png", colormode="color", hierarchical="stacked", mode="spline", max_iterations=10, **PRESETS[preset])
    w, h = src.size
    svg = re.sub(r"<svg[^>]*>", f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}">', svg, count=1)
    return re.sub(r"<\?xml[^>]*>\s*|<!--.*?-->\s*", "", svg, flags=re.S)


def finish(slug, svg, out, source=None):
    """optimize.py (integer relative coords, merged fills) -> recolor.py (fills re-sampled from the source)."""
    with tempfile.TemporaryDirectory() as t:
        raw, opt = Path(t) / "raw.svg", Path(t) / "opt.svg"
        raw.write_text(svg)
        subprocess.run([sys.executable, TOOLS / "optimize.py", raw, opt, "--snap", "6", "--min-area", "24"], check=True)
        subprocess.run([sys.executable, TOOLS / "recolor.py", slug, opt, out, *(["--source", source] if source else [])], check=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("slug"); ap.add_argument("round", type=int)
    ap.add_argument("--preset", nargs="+", default=["fine", "lean"], choices=PRESETS)
    ap.add_argument("--quantize", type=int, metavar="K", default=48, help="0 disables")
    ap.add_argument("--raw", action="store_true")
    a = ap.parse_args()
    d = TOOLS.parent / "assets" / a.slug
    r = d / "rounds" / f"r{a.round:02d}"; r.mkdir(parents=True, exist_ok=True)
    src = Image.open(d / "source.png").convert("RGBA")
    n = max([int(p.stem[1:]) for p in r.glob("a*.svg")] or [0])
    for name in a.preset:
        svg = draft(src, name, a.quantize)
        n += 1
        out = r / f"a{n}.svg"
        if a.raw: out.write_text(svg)
        else: finish(a.slug, svg, out)
        steps = "raw" if a.raw else "optimized + recolored"
        with (r / "plan.md").open("a") as f:
            f.write(f"- a{n}: vtracer preset `{name}`{f', quantized to {a.quantize} colors' if a.quantize else ''}, {steps}.\n")
        print(f"a{n}: {name} ({out.stat().st_size} B)")


if __name__ == "__main__":
    main()
