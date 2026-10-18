#!/usr/bin/env python3
"""ClaudeSVG asset tool: init / eval / pick / feedback / status.

Layout: assets/<slug>/{source.png, asset.json, history.md, final.svg, rounds/rNN/{plan.md, aK.svg, aK.png, sheet.png, scores.json}}
Deps: resvg-py, pillow, numpy, scikit-image  (python3 -m pip install resvg-py scikit-image)
"""
import argparse, io, json, re, sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import resvg_py
from PIL import Image, ImageDraw
from scipy.ndimage import binary_dilation, label
from skimage.color import deltaE_ciede2000, rgb2lab
from skimage.feature import canny
from skimage.metrics import structural_similarity

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
BG = (128, 128, 128)  # neutral matte for comparing transparent art
CELL = 256


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def adir(slug):
    d = ASSETS / slug
    if not (d / "asset.json").exists():
        sys.exit(f"unknown asset '{slug}' (run init first)")
    return d


def load(d):
    return json.loads((d / "asset.json").read_text())


def save(d, meta):
    (d / "asset.json").write_text(json.dumps(meta, indent=2))


def log(d, text):
    with (d / "history.md").open("a") as f:
        f.write(f"\n## {now()}\n{text.strip()}\n")


def rdir(d, rnd):
    return d / "rounds" / f"r{int(rnd):02d}"


def render(svg_path, w, h):
    png = bytes(resvg_py.svg_to_bytes(svg_path=str(svg_path), width=w, height=h))
    return Image.open(io.BytesIO(png)).convert("RGBA")


def matte(img):
    bg = Image.new("RGBA", img.size, BG + (255,))
    return np.asarray(Image.alpha_composite(bg, img).convert("RGB"))


def lint(svg_path):
    s = re.sub(r"<metadata\b.*?</metadata>", "", svg_path.read_text(), flags=re.S)  # ignore provenance blobs
    issues = []
    if "viewBox" not in s: issues.append("no viewBox")
    if re.search(r"<image\b", s): issues.append("embedded raster <image>")
    if re.search(r"<text\b", s): issues.append("<text> element")
    if re.search(r"<filter\b", s): issues.append("<filter> (check engine support/perf)")
    return {
        "bytes": len(s.encode()),
        "paths": len(re.findall(r"<path\b", s)),
        "elements": len(re.findall(r"<[a-zA-Z]", s)) - 1,
        "issues": issues,
    }


def score(src, out):
    a, b = matte(src), matte(out)
    ssim = structural_similarity(a, b, channel_axis=2, data_range=255)
    de = float(deltaE_ciede2000(rgb2lab(a), rgb2lab(b)).mean())
    sa, oa = np.asarray(src)[..., 3] > 127, np.asarray(out)[..., 3] > 127
    union = (sa | oa).sum()
    alpha_iou = float((sa & oa).sum() / union) if union else 1.0
    ea, eb = canny(a.mean(2) / 255, sigma=1.5), canny(b.mean(2) / 255, sigma=1.5)
    # edge F1 with 2px tolerance
    tol = np.ones((5, 5), bool)
    p = (eb & binary_dilation(ea, tol)).sum() / max(eb.sum(), 1)
    r = (ea & binary_dilation(eb, tol)).sum() / max(ea.sum(), 1)
    edge_f1 = float(2 * p * r / (p + r)) if p + r else 0.0
    total = 100 * (0.35 * ssim + 0.25 * (1 - min(de, 40) / 40) + 0.2 * alpha_iou + 0.2 * edge_f1)
    diff = np.abs(a.astype(int) - b.astype(int)).mean(2)
    return {"score": round(total, 1), "ssim": round(float(ssim), 3), "deltaE": round(de, 2),
            "alpha_iou": round(alpha_iou, 3), "edge_f1": round(edge_f1, 3)}, diff


def heat(diff):
    d = np.clip(diff * 3, 0, 255).astype(np.uint8)  # black = match, red→yellow = mismatch
    return Image.fromarray(np.dstack([d, np.clip(d.astype(int) * 2 - 255, 0, 255).astype(np.uint8), d // 8]))


def thumb(img):
    k = CELL / max(img.size)  # fit up or down; nearest when upscaling keeps pixel edges honest
    t = img.resize((max(1, round(img.width * k)), max(1, round(img.height * k))), Image.NEAREST if k > 1 else Image.LANCZOS)
    cell = Image.new("RGB", (CELL, CELL), BG)
    if t.mode == "RGBA":
        cell.paste(t, ((CELL - t.width) // 2, (CELL - t.height) // 2), t)
    else:
        cell.paste(t, ((CELL - t.width) // 2, (CELL - t.height) // 2))
    return cell


def sheet(src, rows, out_path):
    """rows: [(label, render_img, diff_img)] -> columns: source | render | diff."""
    pad, lab = 6, 18
    W, H = 3 * CELL + 4 * pad, len(rows) * (CELL + lab + pad) + pad
    s = Image.new("RGB", (W, H), (24, 24, 24))
    g = ImageDraw.Draw(s)
    st = thumb(src)
    for i, (label, img, dif) in enumerate(rows):
        y = pad + i * (CELL + lab + pad)
        g.text((pad, y), label, fill=(230, 230, 230))
        for j, c in enumerate((st, thumb(img), thumb(dif))):
            s.paste(c, (pad + j * (CELL + pad), y + lab))
    s.save(out_path)


def key_bg(img, tol):
    """Make the opaque background transparent: pixels within `tol` of the corner color, connected to the border."""
    rgb = np.asarray(img.convert("RGB")).astype(int)
    near = np.abs(rgb - rgb[0, 0]).max(2) <= tol
    lab, _ = label(near)
    edge = np.setdiff1d(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]])), [0])
    out = np.asarray(img).copy()
    out[np.isin(lab, edge), 3] = 0
    return Image.fromarray(out)


def cmd_init(a):
    d = ASSETS / a.slug
    if d.exists(): sys.exit(f"asset '{a.slug}' already exists")
    (d / "rounds").mkdir(parents=True)
    src = Image.open(a.raster).convert("RGBA")
    if a.key_bg is not None:
        src.save(d / "source-original.png")
        src = key_bg(src, a.key_bg)
    src.save(d / "source.png")
    meta = {"slug": a.slug, "created": now(), "source": "source.png", "size": list(src.size),
            "origin": str(a.raster), "notes": a.notes or "", "key_bg": a.key_bg, "rounds": [], "final": None}
    save(d, meta)
    (d / "history.md").write_text(f"# {a.slug}\n\nSource: `{a.raster}` ({src.width}x{src.height})\n{a.notes or ''}\n")
    print(d)


def cmd_eval(a):
    d = adir(a.slug); meta = load(d); r = rdir(d, a.round)
    svgs = sorted(r.glob("a*.svg"), key=lambda p: int(re.sub(r"\D", "", p.stem) or 0))
    if not svgs: sys.exit(f"no a*.svg in {r}")
    src = Image.open(d / "source.png").convert("RGBA")
    w, h = src.size
    results, rows = {}, []
    for p in svgs:
        img = render(p, w, h)
        img.save(p.with_suffix(".png"))
        m, diff = score(src, img)
        m["lint"] = lint(p)
        results[p.stem] = m
        flag = " !" + ",".join(m["lint"]["issues"]) if m["lint"]["issues"] else ""
        rows.append((f"{p.stem}  score {m['score']}  ssim {m['ssim']}  dE {m['deltaE']}  "
                     f"edge {m['edge_f1']}  {m['lint']['bytes']}B{flag}", img, heat(diff)))
    sheet(src, rows, r / "sheet.png")
    (r / "scores.json").write_text(json.dumps(results, indent=2))
    plan = (r / "plan.md").read_text() if (r / "plan.md").exists() else ""
    entry = next((x for x in meta["rounds"] if x["round"] == int(a.round)), None)
    if not entry:
        entry = {"round": int(a.round), "created": now()}; meta["rounds"].append(entry)
    entry.update({"evaluated": now(), "attempts": results, "plan": plan, **({} if "feedback" in entry else {"feedback": []})})
    save(d, meta)
    best = max(results, key=lambda k: results[k]["score"])
    log(d, f"**Round {a.round} evaluated** ({len(svgs)} attempts, best by score: {best})\n\n" +
        "\n".join(f"- {k}: {v['score']} (ssim {v['ssim']}, dE {v['deltaE']}, edge {v['edge_f1']}, "
                  f"{v['lint']['bytes']}B, {v['lint']['paths']} paths) {', '.join(v['lint']['issues'])}"
                  for k, v in results.items()))
    print(json.dumps(results, indent=2)); print(f"sheet: {r / 'sheet.png'}")


def cmd_pick(a):
    d = adir(a.slug); meta = load(d)
    p = rdir(d, a.round) / f"{a.attempt}.svg"
    if not p.exists(): sys.exit(f"missing {p}")
    clean = re.sub(r"<metadata\b.*?</metadata>", "", p.read_text(), flags=re.S)
    (d / "final.svg").write_text(re.sub(r'\s+xmlns:c2pa="[^"]*"', "", clean))
    meta["final"] = {"round": int(a.round), "attempt": a.attempt, "at": now(), "why": a.why or ""}
    save(d, meta)
    log(d, f"**Picked r{int(a.round):02d}/{a.attempt} as final.** {a.why or ''}")
    print(d / "final.svg")


def cmd_feedback(a):
    d = adir(a.slug); meta = load(d)
    entry = next((x for x in meta["rounds"] if x["round"] == int(a.round)), None)
    if not entry:
        entry = {"round": int(a.round), "created": now(), "feedback": []}; meta["rounds"].append(entry)
    entry.setdefault("feedback", []).append({"at": now(), "text": a.text})
    save(d, meta)
    log(d, f"**User feedback on round {a.round}:** {a.text}")


def cmd_status(a):
    slugs = [a.slug] if a.slug else sorted(p.name for p in ASSETS.iterdir() if (p / "asset.json").exists())
    for s in slugs:
        m = load(ASSETS / s)
        f = m["final"]
        print(f"{s}: {len(m['rounds'])} rounds, final={'r%02d/%s' % (f['round'], f['attempt']) if f else '-'}")


def main():
    ap = argparse.ArgumentParser(); sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("init"); p.add_argument("slug"); p.add_argument("raster"); p.add_argument("--notes")
    p.add_argument("--key-bg", type=int, metavar="TOL", help="make the border-connected background (corner color ± TOL) transparent")
    p = sp.add_parser("eval"); p.add_argument("slug"); p.add_argument("round", type=int)
    p = sp.add_parser("pick"); p.add_argument("slug"); p.add_argument("round", type=int); p.add_argument("attempt"); p.add_argument("--why")
    p = sp.add_parser("feedback"); p.add_argument("slug"); p.add_argument("round", type=int); p.add_argument("text")
    p = sp.add_parser("status"); p.add_argument("slug", nargs="?")
    a = ap.parse_args()
    globals()[f"cmd_{a.cmd}"](a)


if __name__ == "__main__":
    main()
