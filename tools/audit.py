#!/usr/bin/env python3
"""Find the defect types the owner marks, across the whole image, before a round is shown:

  gap    a shape showing through between two shapes drawn above it, where the source has one of those two
         (a sliver of skin between a shading piece and its outline)
  extra  a blob, sliver or spike of a colour the source has nowhere near (a stray dark tail, a recoloured piece)
  lost   source detail the attempt has nowhere near (a highlight, a shading band, a strap merged away)
  asym   the source is mirror-symmetric there (about its axis) but the attempt is not
  box    a long exactly horizontal / vertical visible edge the source has no edge under (an old box-cut patch)

"Nowhere near" = CIEDE2000 above --de against every pixel of the other image within 1 px, so a 1 px edge shift and
anti-aliasing never count. Prints one line per finding (worst first) and writes a sheet of zoomed crops,
source | attempt as vectors, the finding boxed.

  python3 tools/audit.py <slug> <a.svg> [--out sheet.png] [--top 12] [--de 15] [--min 6] [--json out.json]
"""
import argparse, io, json, re, sys
from pathlib import Path

import numpy as np
import resvg_py
from PIL import Image, ImageDraw
from scipy.ndimage import label
from skimage.color import deltaE_ciede2000, rgb2lab

sys.path.insert(0, str(Path(__file__).resolve().parent))
from svgtool import BG, adir, matte, render
import simplify as S


def near(a, b, de):
    """min over b's 3x3 neighbourhood of dE(a(p), b(q)) > de, as a bool map (edges padded by replication)."""
    H, W = a.shape[:2]; bp = np.pad(b, ((1, 1), (1, 1), (0, 0)), mode="edge"); out = np.full((H, W), np.inf)
    for dy in range(3):
        for dx in range(3): out = np.minimum(out, deltaE_ciede2000(a, bp[dy:dy + H, dx:dx + W]))
    return out > de, out


def comps(mask, minpx):
    lab, n = label(mask, structure=np.ones((3, 3)))
    for k in range(1, n + 1):
        ys, xs = np.nonzero(lab == k)
        if len(ys) >= minpx: yield ys, xs, lab == k


def gaps(svg, src_lab, W, H, z=3):
    """Open seams (simplify.seams): a shape showing through between two others where the source has one of theirs."""
    head, els, _ = S.load(svg)
    shapes = S.shape_list(els)
    ids = S.id_map(S.id_svg(head, [(k, sh["subs"], sh["rule"]) for k, sh in enumerate(shapes)]), W * z, H * z)
    m, _ = S.seams(ids, rgb2lab(np.array([[S.rgb(sh["fill"]) / 255 for sh in shapes]]))[0], src_lab, z)
    return [("gap", int(cx.min()) // z, int(cy.min()) // z, int(np.ptp(cx)) // z + 1, int(np.ptp(cy)) // z + 1, int(len(cy) / z / z) + 1, 20.0)
            for cy, cx, cm in comps(m, 2 * z * z)]


def box_edges(svg, src_lab, svg_lab, W, H, minlen=5.0):
    """Axis-aligned straight segments >= minlen that are visible and sit where the source has no edge."""
    head, els, _ = S.load(svg)
    shapes = S.shape_list(els)
    ids = S.id_map(S.id_svg(head, [(k, sh["subs"], sh["rule"]) for k, sh in enumerate(shapes)]), W, H)
    out = []
    for k, sh in enumerate(shapes):
        for A, hi, ho, closed in sh["subs"]:
            n = len(A)
            for i in range(n if closed else n - 1):
                j = (i + 1) % n; p, q = A[i], A[j]
                if not S.flat(p, p + ho[i], q + hi[j], q): continue
                d = q - p; L = float(np.hypot(*d))
                if L < minlen or min(abs(d[0]), abs(d[1])) > 0.05: continue
                t = np.linspace(0.15, 0.85, max(3, int(L)))[:, None]; pts = p + t * d
                nrm = np.array([-d[1], d[0]]) / L
                a_, b_ = (np.clip(np.rint(pts + s * nrm - 0.5).astype(int), 0, [W - 1, H - 1]) for s in (1.2, -1.2))
                if not ((ids[a_[:, 1], a_[:, 0]] == k) | (ids[b_[:, 1], b_[:, 0]] == k)).mean() > 0.7: continue
                cs = deltaE_ciede2000(src_lab[a_[:, 1], a_[:, 0]], src_lab[b_[:, 1], b_[:, 0]]).mean()
                cv = deltaE_ciede2000(svg_lab[a_[:, 1], a_[:, 0]], svg_lab[b_[:, 1], b_[:, 0]]).mean()
                if cs < 6 and cv > 6:
                    lo = np.minimum(p, q); out.append(("box", int(lo[0]) - 1, int(lo[1]) - 1, int(abs(d[0])) + 3, int(abs(d[1])) + 3, int(L), float(cv - cs)))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("slug"); ap.add_argument("svg")
    ap.add_argument("--out"); ap.add_argument("--json"); ap.add_argument("--top", type=int, default=12)
    ap.add_argument("--de", type=float, default=15); ap.add_argument("--min", type=int, default=6)
    ap.add_argument("--axis", type=float, help="mirror axis x (default: the source's best, over the figure)")
    a = ap.parse_args()
    d = adir(a.slug)
    src_im = Image.open(d / "source.png").convert("RGBA"); W, H = src_im.size
    src = matte(src_im); svg = matte(render(a.svg, W, H))
    sl, vl = rgb2lab(src / 255), rgb2lab(svg / 255)
    extra, ev = near(vl, sl, a.de); lost, lv = near(sl, vl, a.de)
    found = []
    for ys, xs, m in comps(extra, a.min):
        found.append(("extra", int(xs.min()), int(ys.min()), int(np.ptp(xs)) + 1, int(np.ptp(ys)) + 1, len(ys), float(ev[m].mean())))
    for ys, xs, m in comps(lost & ~extra, a.min):
        found.append(("lost", int(xs.min()), int(ys.min()), int(np.ptp(xs)) + 1, int(np.ptp(ys)) + 1, len(ys), float(lv[m].mean())))
    alpha = np.asarray(src_im)[..., 3] > 127
    ys, xs = np.nonzero(alpha)
    ax = a.axis if a.axis is not None else S.axis_of(src, (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1), reach=12)
    n2 = int(round(2 * ax)); cols = n2 - 1 - np.arange(W); ok = (cols >= 0) & (cols < W)
    flip = lambda img: np.where(ok[None, :, None], img[:, np.clip(cols, 0, W - 1)], img)
    sym_src = ~near(sl, flip(sl), 5)[0]
    asym = near(vl, flip(vl), 12)[0] & sym_src & alpha & ok[None, :] & (np.arange(W)[None, :] < ax)
    for ys, xs, m in comps(asym, 2 * a.min):
        found.append(("asym", int(xs.min()), int(ys.min()), int(np.ptp(xs)) + 1, int(np.ptp(ys)) + 1, len(ys), 12.0))
    found += box_edges(a.svg, sl, vl, W, H) + gaps(a.svg, sl, W, H)
    found.sort(key=lambda f: -f[5] * f[6])
    for f in found: print(f"{f[0]:5s} {f[1]},{f[2]} {f[3]}x{f[4]}  {f[5]}px  dE {f[6]:.0f}")
    print(f"{len(found)} findings ({', '.join(f'{k} {sum(f[0] == k for f in found)}' for k in ('gap', 'extra', 'lost', 'asym', 'box'))}); mirror axis x={ax:g}")
    if a.json: Path(a.json).write_text(json.dumps([dict(zip(("kind", "x", "y", "w", "h", "px", "de"), f)) for f in found], indent=1))
    if a.out and found:
        tiles, text = [], open(a.svg).read()
        for kind, x, y, w, h, px, de in found[:a.top]:
            r = max(w, h) // 2 + 10; cx, cy = x + w // 2, y + h // 2
            x0, y0 = max(cx - r, 0), max(cy - r, 0); x1, y1 = min(x0 + 2 * r, W), min(y0 + 2 * r, H)
            z = max(1, 220 // (y1 - y0)); tw, th = (x1 - x0) * z, (y1 - y0) * z
            s_t = Image.fromarray(src[y0:y1, x0:x1]).resize((tw, th), Image.NEAREST)
            vb = re.sub(r'viewBox="[^"]*"', f'viewBox="{x0} {y0} {x1 - x0} {y1 - y0}"', text, count=1)
            v_t = Image.fromarray(matte(Image.open(io.BytesIO(bytes(resvg_py.svg_to_bytes(svg_string=vb, width=tw, height=th)))).convert("RGBA")))
            t = Image.new("RGB", (tw * 2 + 4, th + 16), (255, 255, 255)); t.paste(s_t, (0, 16)); t.paste(v_t, (tw + 4, 16))
            g = ImageDraw.Draw(t); g.text((2, 2), f"{kind} {x},{y} {w}x{h} {px}px", fill=(0, 0, 0))
            for o in (0, tw + 4): g.rectangle([o + (x - x0) * z, 16 + (y - y0) * z, o + (x - x0 + w) * z, 16 + (y - y0 + h) * z], outline=(255, 0, 255), width=2)
            tiles.append(t)
        cw = max(t.width for t in tiles); ch = max(t.height for t in tiles); per = 3
        sheet = Image.new("RGB", (cw * per + 6 * (per - 1), (ch + 6) * ((len(tiles) + per - 1) // per)), (255, 255, 255))
        for i, t in enumerate(tiles): sheet.paste(t, ((i % per) * (cw + 6), (i // per) * (ch + 6)))
        sheet.save(a.out); print(f"sheet: {a.out}")


if __name__ == "__main__":
    main()
