#!/usr/bin/env python3
"""Make a traced SVG read as designed shapes instead of pixel-faithful fragments. Two passes, ported from
svg-editor (.claude/docs/SIMPLIFY.md, features/curve_reduce.gd, .claude/docs/RASTER_TRACE.md):

1. merge -- a crisp ID-buffer render gives every shape's VISIBLE pixels. Specks (visible area < --speck) and
   slivers (2*area/perimeter < --thin) fold into the neighbour they share the longest border with; near tones
   (--tone DE:AREA tiers: CIEDE2000 < DE and visible area < AREA) fold into the longest-border LARGER neighbour
   among the close tones (small fragments of one stroke merge; big shading bands stay).
   A folded shape is deleted when what lies under it already has the target colour, recoloured otherwise.
   With --src, a fold that would make the shape's visible pixels clearly further from the source (mean CIEDE2000
   up by > --keep) is refused: a strap, a highlight or a shading band the source shows stays. Recoloured = locked.
2. reduce -- CurveReduce per subpath: anchors are removed cheapest-first from a heap; tangents are fixed once
   from the original geometry (smooth anchors share one; corners keep both sides: turns past 45 deg, and polygon
   corners, > 35 deg between two straight 8 px runs); a corner costs at least its shorter leg, so real corners
   survive; each candidate is a Graphics Gems least-squares cubic along those tangents, costed by its TRUE max
   deviation from the original curve. Kept anchors never move. Flat results become `l`; a ring that gains
   self-crossings retries at 1/2 and 1/4 tolerance, else stays as it was.
3. snap (--snap G with --src) -- after reduce: where a strip (<= G px) of the shape X under a shape A shows between A
   and X's edge and the source does not show X there, A absorbs a patch over it clipped exactly to X's outline, so a
   shading piece and the outline beside it share one curve (no seam). Only shades of a fill (--snap-tone), so line
   art (eyes, brows) never grows into the skin; whole image is safe, --box limits it. --contain (before snap) is the
   inverse: a shading piece spilling past its fill's outline is clipped to it where the source doesn't need the spill.

  python3 tools/simplify.py <in.svg> <out.svg> [--tol 1] [--speck 12] [--thin 1.25] [--thin-area 60] [--thin-de 20]
                            [--tone 6:60 --tone 1.5:600] [--src source.png --keep 3] [--box x,y,w,h ...]
                            [--cut x,y,w,h ...] [--snap 2] [--prec 1] [--report]

Units are viewBox px. --tol 0 skips reduce, --speck 0 --thin 0 --tone 0:0 skips merge. --box (repeatable) limits both
passes to shapes whose bbox meets a box, and reduce to the anchors inside it (local straightening at a high --tol).
--cut x,y,w,h[,L] drops subpaths wholly inside a box (only fills with lum < L) first, for a feature redrawn with `trace.py --fit`;
--drop E[.i] drops one element (or subpath) by the numbers --list prints.
Groups (<g id>) are kept; fills move onto the paths.
"""
import argparse, heapq, io, math, re

import numpy as np
import resvg_py
from PIL import Image
from skimage.color import deltaE_ciede2000, rgb2lab

JND = 2.3  # CIEDE2000 just-noticeable difference: source ties within it count as ties
TOK = re.compile(r"[MmLlHhVvCcZz]|-?(?:\d+\.?\d*|\.\d+)(?:e-?\d+)?")
CORNER_DEG, DENSE, MAX_EV, NEWTON, RETRY = 45.0, 24, 128, 2, (1.0, 0.5, 0.25)
RUN, RUN_DEG, RUN_DEV, SHARP = 8.0, 35.0, 0.45, 0.7  # polygon corners: a > RUN_DEG turn between two straight RUN px runs (a pixel circle's facets turn less)
T = np.linspace(0, 1, DENSE + 1)


# ---------- svg in/out ----------

def affine(s):
    """transform attribute -> 2x3 matrix (translate / scale / matrix, composed left to right)."""
    m = np.eye(3)
    for f, args in re.findall(r"(\w+)\(([^)]*)\)", s or ""):
        v = [float(x) for x in re.split(r"[ ,]+", args.strip())]
        if f == "translate": t = [[1, 0, v[0]], [0, 1, v[1] if len(v) > 1 else 0]]
        elif f == "scale": t = [[v[0], 0, 0], [0, v[1] if len(v) > 1 else v[0], 0]]
        elif f == "matrix": t = [[v[0], v[2], v[4]], [v[1], v[3], v[5]]]
        else: raise SystemExit(f"unsupported transform {f}")
        m = m @ np.vstack([t, [0, 0, 1]])
    return m


def subpaths(d, m):
    """Path data -> [(anchors (n,2), h_in (n,2), h_out (n,2), closed)], handles as offsets from their anchor."""
    out, toks, i, cmd, cur, start = [], TOK.findall(d), 0, None, np.zeros(2), np.zeros(2)
    segs = []  # [(p0, c0, c1, p1)] of the current subpath

    def flush(closed):
        if not segs: return
        if closed and np.abs(segs[-1][3] - segs[0][0]).max() > 1e-6:
            segs.append((segs[-1][3], segs[-1][3], segs[0][0], segs[0][0]))
        n = len(segs)
        A = np.array([s[0] for s in segs] + ([] if closed else [segs[-1][3]]))
        hi, ho = np.zeros_like(A), np.zeros_like(A)
        for k, (p0, c0, c1, p1) in enumerate(segs):
            ho[k] = c0 - p0; hi[(k + 1) % len(A)] = c1 - p1
        L, t = m[:2, :2], m[:2, 2]
        out.append((A @ L.T + t, hi @ L.T, ho @ L.T, closed)); segs.clear()

    while i < len(toks):
        if toks[i].isalpha(): cmd = toks[i]; i += 1
        rel, c = cmd.islower(), cmd.upper()
        if c == "Z":
            flush(True); cur = start.copy(); continue
        n = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6}[c]
        v = np.array([float(x) for x in toks[i:i + n]]); i += n
        if c == "H": v = np.array([v[0] + (cur[0] if rel else 0), cur[1]]); rel = False
        if c == "V": v = np.array([cur[0], v[0] + (cur[1] if rel else 0)]); rel = False
        pts = v.reshape(-1, 2) + (cur if rel else 0)
        if c == "M":
            flush(False); cur = start = pts[0]; cmd = "l" if rel else "L"; continue
        if c in "LHV": segs.append((cur, cur, pts[0], pts[0]))
        else: segs.append((cur, pts[0], pts[1], pts[2]))
        cur = pts[-1]
    flush(False)
    return out


def prim(name, at):
    """ellipse / circle / rect -> path data (for the ID buffer; the element itself is written back verbatim)."""
    g = lambda k, d=0: float(at.get(k, d))
    if name == "rect":
        x, y, w, h = g("x"), g("y"), g("width"), g("height")
        rx = min(g("rx", at.get("ry", 0)), w / 2); ry = min(g("ry", at.get("rx", 0)), h / 2)
        if not rx or not ry: return f"M{x} {y}H{x + w}V{y + h}H{x}Z"
        kx, ky = rx * 0.4477, ry * 0.4477  # 1 - kappa
        return (f"M{x + rx} {y}H{x + w - rx}C{x + w - kx} {y} {x + w} {y + ky} {x + w} {y + ry}V{y + h - ry}"
                f"C{x + w} {y + h - ky} {x + w - kx} {y + h} {x + w - rx} {y + h}H{x + rx}C{x + kx} {y + h} {x} {y + h - ky} {x} {y + h - ry}"
                f"V{y + ry}C{x} {y + ky} {x + kx} {y} {x + rx} {y}Z")
    cx, cy = g("cx"), g("cy"); rx, ry = (g("r"), g("r")) if name == "circle" else (g("rx"), g("ry"))
    kx, ky = rx * 0.5523, ry * 0.5523
    return (f"M{cx + rx} {cy}C{cx + rx} {cy + ky} {cx + kx} {cy + ry} {cx} {cy + ry}C{cx - kx} {cy + ry} {cx - rx} {cy + ky} {cx - rx} {cy}"
            f"C{cx - rx} {cy - ky} {cx - kx} {cy - ry} {cx} {cy - ry}C{cx + kx} {cy - ry} {cx + rx} {cy - ky} {cx + rx} {cy}Z")


def load(path):
    """-> (svg open tag, [element {group, fill, subs}], {group id: open tag})"""
    text = re.sub(r"<\?xml.*?\?>|<metadata\b.*?</metadata>|<!--.*?-->", "", open(path).read(), flags=re.S)
    head = re.search(r"<svg\b[^>]*>", text).group(0)
    els, groups, stack = [], {}, [(None, None, np.eye(3))]  # (group id, fill, matrix)
    for tag in re.finditer(r"<(/?)(g|path|ellipse|circle|rect)\b([^>]*?)(/?)>", text):
        close, name, attrs, selfclose = tag.groups()
        if close:
            if name == "g": stack.pop()
            continue
        at = dict(re.findall(r'([\w-]+)="([^"]*)"', attrs))
        gid, fill, m = stack[-1]
        m = m @ affine(at.get("transform"))
        if name == "g":
            gid = at.get("id", f"g{len(groups)}"); groups[gid] = f'<g id="{gid}">'
            if not selfclose: stack.append((gid, at.get("fill", fill), m))
            continue
        el = {"group": gid, "fill": at.get("fill", fill or "#000").lower(), "rule": at.get("fill-rule"), "subs": subpaths(at["d"] if name == "path" else prim(name, at), m)}
        if name != "path": el["raw"] = tag.group(0)  # hand-made primitive: kept verbatim, never reduced
        els.append(el)
    return head, els, groups


def num(x, prec):
    s = f"{x:.{prec}f}".rstrip("0").rstrip(".") if prec else str(int(round(x)))
    return "0" if s in ("-0", "") else s


def flat(p0, c0, c1, p1, eps=0.35):
    ch = p1 - p0; L2 = ch @ ch
    if L2 < 1e-12: return np.abs(c0 - p0).max() < eps and np.abs(c1 - p1).max() < eps
    for c in (c0, c1):
        t = (c - p0) @ ch / L2
        if t < -0.05 or t > 1.05 or abs(ch[0] * (c - p0)[1] - ch[1] * (c - p0)[0]) / math.sqrt(L2) > eps: return False
    return True


def emit(subs, prec):
    """Subpaths -> relative path data; coordinates are rounded absolute values, so relative steps never drift."""
    q = 10 ** prec
    r = lambda p: np.round(np.asarray(p) * q) / q
    out, cur, last = [], np.zeros(2), None

    def put(letter, vals):
        nonlocal last
        body = re.sub(r" (?=-)", "", " ".join(num(v, prec) for v in vals))
        out.append(("" if last == letter else letter) + (" " if last == letter and not body.startswith("-") else "") + body)
        last = letter

    for A, hi, ho, closed in subs:
        n = len(A); a0 = r(A[0])
        out.append(("M" if not out else "m") + re.sub(r" (?=-)", "", " ".join(num(v, prec) for v in (a0 if not out else a0 - cur))))
        cur, last = a0, ("l" if len(out) > 1 else None)  # implicit pairs after M are absolute, after m relative
        for k in range(n if closed else n - 1):
            j = (k + 1) % n
            p0, c0, c1, p1 = A[k], A[k] + ho[k], A[j] + hi[j], A[j]
            e = r(p1)
            if flat(p0, c0, c1, p1):
                if closed and j == 0: break  # z draws the closing line
                if np.any(e != cur): put("l", e - cur)
            else: put("c", np.concatenate([r(c0) - cur, r(c1) - cur, e - cur]))
            cur = e
        if closed: out.append("z"); cur = a0; last = None
    return "".join(out)


def write(path, head, els, groups, prec):
    lines, open_g = [head], None
    merged = []  # z-adjacent same fill + same group -> one element
    for e in els:
        if not e["subs"]: continue
        if merged and merged[-1]["fill"] == e["fill"] and merged[-1]["group"] == e["group"] and merged[-1].get("rule") == e.get("rule") and "raw" not in e and "raw" not in merged[-1]: merged[-1]["subs"] += e["subs"]
        else: merged.append({**e, "subs": list(e["subs"])})
    for e in merged:
        if e["group"] != open_g:
            if open_g: lines.append("</g>")
            if e["group"]: lines.append(groups[e["group"]])
            open_g = e["group"]
        rule = f' fill-rule="{e["rule"]}"' if e.get("rule") else ""
        lines.append(re.sub(r'fill="[^"]*"', f'fill="{e["fill"]}"', e["raw"]) if "raw" in e else f'<path fill="{e["fill"]}"{rule} d="{emit(e["subs"], prec)}"/>')
    if open_g: lines.append("</g>")
    open(path, "w").write("\n".join(lines) + "\n</svg>\n")
    return len(merged)


# ---------- curve reduce ----------

def bez(p0, c0, c1, p1, t=T):
    t = t[:, None]; it = 1 - t
    return it ** 3 * p0 + 3 * it * it * t * c0 + 3 * it * t * t * c1 + t ** 3 * p1


def unit(v):
    n = math.hypot(*v)
    return v / n if n > 1e-9 else None


def max_dev(ev, poly):
    a, ab = poly[:-1], poly[1:] - poly[:-1]
    ap = ev[:, None] - a[None]
    t = np.clip((ap * ab).sum(-1) / np.maximum((ab * ab).sum(-1), 1e-12), 0, 1)
    d = ap - t[..., None] * ab
    return float(np.sqrt((d * d).sum(-1).min(1).max()))


def fit(p0, t1, t2, p3, ev):
    """Cubic p0->p3 leaving along t1 and arriving along t2 (both forward): GenerateBezier handle-length solve +
    NEWTON reparameterize passes; error is the true max deviation of the evidence from the fitted curve."""
    chord = math.hypot(*(p3 - p0))
    if len(ev) < 2 or chord < 1e-9: return p0, p3, 0.0
    f = (p3 - p0) / chord
    th1, th2 = (t1 if t1 is not None else f), -(t2 if t2 is not None else f)
    u = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(ev, axis=0).T))]); u /= max(u[-1], 1e-9)
    for k in range(1 + NEWTON):
        it = 1 - u
        b0, b1, b2, b3 = it ** 3, 3 * it * it * u, 3 * it * u * u, u ** 3
        A0, A1 = b1[:, None] * th1, b2[:, None] * th2
        tmp = ev - (np.outer(b0 + b1, p0) + np.outer(b2 + b3, p3))
        c00, c01, c11 = (A0 * A0).sum(), (A0 * A1).sum(), (A1 * A1).sum()
        x0, x1 = (A0 * tmp).sum(), (A1 * tmp).sum()
        det, al, ar = c00 * c11 - c01 * c01, chord / 3, chord / 3
        if abs(det) > 1e-12:
            l, r = (x0 * c11 - x1 * c01) / det, (c00 * x1 - c01 * x0) / det
            if min(l, r) >= max(chord * 1e-6, 1e-9): al, ar = min(l, 2 * chord), min(r, 2 * chord)
        c0, c1 = p0 + th1 * al, p3 + th2 * ar
        if k < NEWTON:  # one Newton-Raphson step per evidence point
            it = (1 - u)[:, None]; uu = u[:, None]
            q = bez(p0, c0, c1, p3, u)
            d1 = 3 * it * it * (c0 - p0) + 6 * it * uu * (c1 - c0) + 3 * uu * uu * (p3 - c1)
            d2 = 6 * it * (c1 - 2 * c0 + p0) + 6 * uu * (p3 - 2 * c1 + c0)
            num_, den = ((q - ev) * d1).sum(1), (d1 * d1).sum(1) + ((q - ev) * d2).sum(1)
            u = np.clip(np.where(np.abs(den) > 1e-12, u - num_ / np.where(np.abs(den) > 1e-12, den, 1), u), 0, 1)
    return c0, c1, max_dev(ev, bez(p0, c0, c1, p3))


def decimate(pts):
    return pts if len(pts) <= MAX_EV else pts[np.rint(np.linspace(0, len(pts) - 1, MAX_EV)).astype(int)]


def secant(pts, L=3.0):
    """Direction from pts[0] to the first sample at least L away (robust to integer-rounded handles)."""
    d = np.hypot(*(pts - pts[0]).T)
    k = int(np.argmax(d >= L)) if (d >= L).any() else len(pts) - 1
    return unit(pts[k] - pts[0])


def neg(v): return None if v is None else -v


def walk(A, ev, closed, i, fwd, L):
    """Curve points leaving anchor i forwards / backwards until one is L px from it (ev: dense samples per segment)."""
    n, pts, k = len(A), [A[i]], i
    for _ in range(len(ev)):
        if not fwd and not closed and k == 0 or fwd and not closed and k == n - 1: break
        seg = ev[k] if fwd else ev[(k - 1) % n][::-1]
        pts.append(seg[1:]); k = (k + (1 if fwd else -1)) % n
        if math.hypot(*(A[k] - A[i])) >= L: break
    return np.vstack(pts)


def raw_tangents(A, hi, ho, closed, ev, L=3.0):
    """Per anchor (in, out) forward unit tangents: the handle when it is long enough to trust, else a secant to the
    curve point L px away, walking across short segments (traced data has 1 px segments and integer handles)."""
    n, out = len(A), []
    for i in range(n):
        ri = (unit(-hi[i]) if math.hypot(*hi[i]) >= 4 else neg(secant(walk(A, ev, closed, i, False, L), L))) if closed or i > 0 else None
        ro = (unit(ho[i]) if math.hypot(*ho[i]) >= 4 else secant(walk(A, ev, closed, i, True, L), L)) if closed or i < n - 1 else None
        out.append((ri, ro))
    return out


def leg(P, L):
    """Chord of polyline P's first L px: (unit direction, max deviation of P from it, whether P is that long)."""
    d = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(P, axis=0).T))])
    k = min(int(np.searchsorted(d, L)), len(P) - 1)
    u = unit(P[k] - P[0])
    if u is None: return None, 0.0, False
    q = P[:k + 1] - P[0]
    return u, float(np.abs(q[:, 0] * u[1] - q[:, 1] * u[0]).max()), d[k] >= L - 1e-6


def run_corner(back, fwd, s=1.0):
    """A milder turn (> RUN_DEG) between two straight runs (RUN px each, within RUN_DEV): a polygon's corner, which
    the 45 deg rule smooths away (svg-editor RasterRingFit's CORNER_RUN rule, for any direction)."""
    b, db, rb = leg(back, RUN * s); f, df, rf = leg(fwd, RUN * s); b2, f2 = leg(back, 2 * s)[0], leg(fwd, 2 * s)[0]
    if b is None or f is None or b2 is None or f2 is None or not (rb and rf) or max(db, df) >= RUN_DEV * s: return False
    t = turn(-b, f)
    return t > RUN_DEG and turn(-b2, f2) > SHARP * t


def turn(ri, ro):
    return 180.0 if ri is None or ro is None else math.degrees(math.acos(np.clip(ri @ ro, -1, 1)))


def reduce(sub, tol, corners=None, allow=None, tan=None):
    """CurveReduce. corners=None classifies anchors (turn > CORNER_DEG, or a polygon corner between straight runs); a
    given set is used instead and pinned. allow (bool per anchor) limits which anchors may go; tan {i: (in, out)}
    overrides an anchor's tangents (None keeps one)."""
    A, hi, ho, closed = sub
    n = len(A); min_n = 3 if closed else 2
    if n <= min_n or tol <= 0: return sub
    nseg = n if closed else n - 1
    ev = {k: bez(A[k], A[k] + ho[k], A[(k + 1) % n] + hi[(k + 1) % n], A[(k + 1) % n]) for k in range(nseg)}
    t_in, t_out, corner = [None] * n, [None] * n, set()
    for i, (ri, ro) in enumerate(raw_tangents(A, hi, ho, closed, ev)):
        if (i in corners) if corners is not None else turn(ri, ro) > CORNER_DEG or ri is not None and ro is not None and run_corner(walk(A, ev, closed, i, False, RUN), walk(A, ev, closed, i, True, RUN)):
            corner.add(i); t_in[i], t_out[i] = ri, ro
        else:
            t_in[i] = t_out[i] = unit(ri + ro) if ri is not None and ro is not None and unit(ri + ro) is not None else (ro if ro is not None else ri)
        if tan and i in tan:
            t_in[i] = tan[i][0] if tan[i][0] is not None else t_in[i]; t_out[i] = tan[i][1] if tan[i][1] is not None else t_out[i]
    prev = [(i - 1) % n for i in range(n)]; nxt = [(i + 1) % n for i in range(n)]
    if not closed: prev[0] = nxt[n - 1] = -1
    removable = [(closed or 0 < i < n - 1) and (corners is None or i not in corners) and (allow is None or allow[i]) for i in range(n)]
    alive, count, stamp, pend, heap = [True] * n, n, [0] * n, {}, []
    new_out, new_in = ho.copy(), hi.copy()

    def recost(i):
        p, q = prev[i], nxt[i]
        if p == -1 or q == -1 or p == q: pend.pop(i, None); return
        span = decimate(np.concatenate([ev[p], ev[i]]))
        c0, c1, err = fit(A[p], t_out[p], t_in[q], A[q], span)
        if i in corner: err = max(err, min(math.hypot(*(A[i] - A[p])), math.hypot(*(A[q] - A[i]))))
        stamp[i] += 1; pend[i] = (c0, c1, span)
        heapq.heappush(heap, (err, i, stamp[i]))

    for i in range(n):
        if removable[i]: recost(i)
    while count > min_n and heap:
        cost, i, st = heapq.heappop(heap)
        if st != stamp[i] or not alive[i]: continue
        if cost > tol: break
        p, q = prev[i], nxt[i]
        c0, c1, span = pend[i]
        alive[i] = False; count -= 1; nxt[p], prev[q] = q, p
        ev[p] = span; del ev[i]
        new_out[p], new_in[q] = c0 - A[p], c1 - A[q]
        for j in (p, q):
            stamp[j] += 1
            if removable[j]: recost(j)
    keep = [i for i in range(n) if alive[i]]
    return A[keep], new_in[keep], new_out[keep], closed


def ring(sub, steps):
    A, hi, ho, closed = sub
    n = len(A)
    t = np.linspace(0, 1, steps + 1)[:-1]
    pts = [bez(A[k], A[k] + ho[k], A[(k + 1) % n] + hi[(k + 1) % n], A[(k + 1) % n], t) for k in range(n if closed else n - 1)]
    return np.concatenate(pts + ([] if closed else [A[-1:]]))


def crossings(poly, closed):
    """Proper crossings between non-adjacent edges of a polyline (chunked numpy)."""
    P = np.vstack([poly, poly[:1]]) if closed else poly
    a, b = P[:-1], P[1:]
    E = len(a); total = 0
    if E < 4: return 0
    cr = lambda o, p, q: (p[..., 0] - o[..., 0]) * (q[..., 1] - o[..., 1]) - (p[..., 1] - o[..., 1]) * (q[..., 0] - o[..., 0])
    for s in range(0, E, 256):
        i = np.arange(s, min(E, s + 256))[:, None]; j = np.arange(E)[None]
        ok = (j > i + 1) & ~((i == 0) & (j == E - 1) & closed)
        A1, B1, A2, B2 = a[i[:, 0]][:, None], b[i[:, 0]][:, None], a[None], b[None]
        d1, d2, d3, d4 = cr(A2, B2, A1), cr(A2, B2, B1), cr(A1, B1, A2), cr(A1, B1, B2)
        total += int((ok & (d1 * d2 < 0) & (d3 * d4 < 0)).sum())
    return total


def reduce_safe(sub, tol, corners=None, allow=None, tan=None, base=None):
    """base: the input's own crossing count when known (a contour has none), else counted."""
    base = crossings(ring(sub, 4), sub[3]) if base is None else base
    for f in RETRY:
        r = reduce(sub, tol * f, corners, allow, tan)
        if len(r[0]) == len(sub[0]) or crossings(ring(r, 4), r[3]) <= base: return r
    return sub


def contours(field, sigma, min_area):
    """Closed sub-pixel 0.5-level contours of a (blurred) mask, in pixel-edge coordinates (pixel j spans [j, j+1))."""
    from scipy.ndimage import gaussian_filter
    from skimage.measure import find_contours
    f = np.pad(np.asarray(field, float), 2)
    out = []
    for c in find_contours(gaussian_filter(f, sigma) if sigma else f, 0.5):
        P = c[:-1, ::-1] - 1.5  # (x, y); -2 pad, +0.5 index -> edge
        if len(P) >= 4 and abs(area_of(P)) >= min_area: out.append(P)
    return out


def area_of(P): return 0.5 * float(np.sum(P[:, 0] * np.roll(P[:, 1], -1) - np.roll(P[:, 0], -1) * P[:, 1]))


def corners_closed(P, s=1.0, sigma=0.0):
    """Corner indices of a closed contour (s = mask px per source px): a sharp turn (> CORNER_DEG over 4 px that keeps
    > SHARP of it over 2 px; a rounded tip keeps about half, so it stays a curve) or a polygon corner (> RUN_DEG between
    two straight RUN px runs, again > SHARP of it within 2 px); the strongest within 4 px wins. A blur-rounded corner
    moves to where its legs meet."""
    n = len(P)
    X = np.vstack([P, P[:1]]); arc = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(X, axis=0).T))]); total = arc[-1]
    a0 = arc[:-1]
    at = lambda q: np.stack([np.interp(q % total, arc, X[:, 0]), np.interp(q % total, arc, X[:, 1])], 1)

    def tw(L):
        b, f = at(a0 - L) - P, at(a0 + L) - P
        c = -(b * f).sum(1) / np.maximum(np.hypot(*b.T) * np.hypot(*f.T), 1e-12)
        return np.degrees(np.arccos(np.clip(c, -1, 1)))

    def dev(L):
        e = at(a0 + L) - P; e /= np.maximum(np.hypot(*e.T), 1e-12)[:, None]
        return np.max([np.abs((lambda q: q[:, 0] * e[:, 1] - q[:, 1] * e[:, 0])(at(a0 + L * t) - P)) for t in (0.25, 0.5, 0.75)], 0)

    if total < 8 * s: return set()
    t4 = tw(4 * s)
    hit = (t4 > CORNER_DEG) & (tw(2 * s) > SHARP * t4)
    if total > 3 * RUN * s:  # concentrated (most of it within 2 px), so a gentle curve never qualifies
        t8 = tw(RUN * s)
        hit |= (t8 > RUN_DEG) & (tw(2 * s) > SHARP * t8) & (dev(RUN * s) < RUN_DEV * s) & (dev(-RUN * s) < RUN_DEV * s)
    out = set()
    for i in sorted(np.nonzero(hit)[0], key=lambda i: -t4[i]):  # strongest first, one per 4 px
        if all(min(abs(a0[i] - a0[j]), total - abs(a0[i] - a0[j])) > 4 * s for j in out): out.add(int(i))
    if sigma:  # sharpen: intersect the two leg lines, sampled clear of the blur
        for i in out:
            p, q = at(a0[i] - np.array([2 * sigma + 2.5 * s, 2 * sigma + 0.5 * s])), at(a0[i] + np.array([2 * sigma + 0.5 * s, 2 * sigma + 2.5 * s]))
            u, v = p[1] - p[0], q[1] - q[0]; den = u[0] * v[1] - u[1] * v[0]
            if abs(den) < 1e-9: continue
            t = ((q[0] - p[0])[0] * v[1] - (q[0] - p[0])[1] * v[0]) / den
            c = p[0] + t * u
            if math.hypot(*(c - P[i])) < 2 * sigma + 0.5 * s: P[i] = c
    return out


def fit_ring(P, tol, s=1.0, sigma=0.0, smooth=()):
    """smooth: points (contour coords) whose nearby corners (within 4 px) are dropped, so that end stays one curve."""
    cs = {i for i in corners_closed(P, s, sigma) if all(math.hypot(*(P[i] - q)) > 4 * s for q in smooth)}
    P, cs = decimate_ring(P, cs, 0.15 * tol)
    z = np.zeros_like(P)
    return reduce_safe((P, z, z.copy(), True), tol, cs, base=0)


def decimate_ring(P, cs, eps):
    """Douglas-Peucker between corners (RASTER_TRACE decimates to 0.2 of the tolerance before fitting: the fit is
    many times cheaper on what survives, and the chords stay within eps of the contour). -> (points, corner ids)."""
    from skimage.measure import approximate_polygon
    n = len(P); cut = sorted(cs) or [0, int(np.argmax(np.hypot(*(P - P[0]).T)))]
    out, ids = [], set()
    for a, b in zip(cut, cut[1:] + [cut[0] + n]):
        piece = approximate_polygon(P[np.arange(a, b + 1) % n], eps)
        if a in cs: ids.add(len(out))
        out.extend(piece[:-1])
    return np.array(out), ids


def fit_mask(mask, tol, sigma=0.7, min_area=12, s=1.0, smooth=()):
    """Binary mask -> clean subpaths (RASTER_TRACE ring fit): sub-pixel contours of the blurred mask, real corners
    (corners_closed) pinned, the rest CurveReduced. s = mask px per source px (corner rule lengths)."""
    return [fit_ring(P, tol, s, sigma, smooth) for P in contours(mask, sigma, min_area)]


def mirror_field(m, ax):
    """Average a mask with its mirror image about x = ax (pixel-edge coords): symmetric, 0.5 where the sides disagree."""
    m = np.asarray(m, float); n2 = int(round(2 * ax)); c = n2 - 1 - np.arange(m.shape[1])
    f = np.zeros_like(m); ok = (c >= 0) & (c < m.shape[1]); f[:, ok] = m[:, c[ok]]
    return (m + f) / 2


def axis_of(rgb, box, step=0.5, reach=8):
    """x of the best mirror axis of an image region (x0, y0, x1, y1): mean colour difference to the mirror image,
    over half-pixel candidates within reach px of the box centre."""
    x0, y0, x1, y1 = box; img = np.asarray(rgb, float)[y0:y1]
    best = None
    for ax in np.arange((x0 + x1) / 2 - reach, (x0 + x1) / 2 + reach + 1e-9, step):
        r = int(min(ax - x0, x1 - ax)); n2 = int(round(2 * ax))
        if r < 2: continue
        c = np.arange(int(round(ax - r)), int(round(ax)))
        err = np.abs(img[:, c] - img[:, n2 - 1 - c]).mean()
        if best is None or err < best[0]: best = (err, float(ax))
    return best[1]


def mirror_sub(sub, ax):
    """Reflect about x = ax and reverse, so the reflected ring keeps its winding (fill rule stays valid)."""
    A, hi, ho, closed = sub
    fx = lambda V: V * [-1, 1]
    return fx(A[::-1]) + [2 * ax, 0], fx(ho[::-1]), fx(hi[::-1]), closed


def fit_sym(field, ax, tol, sigma, min_area, s=1.0):
    """Exactly mirror-symmetric fit of a field symmetric about x = ax: a contour crossing the axis twice is fitted on
    its left half (axis ends perpendicular to it unless they are corners) and reflected; a contour wholly left of the
    axis is fitted and reflected for its right twin. Anything else is fitted as it is."""
    Ps = contours(field, sigma, min_area)
    lefts = [P.mean(0) for P in Ps if (P[:, 0] < ax).all()]
    out = []
    for P in Ps:
        dx = P[:, 0] - ax
        if (dx < 0).all():
            r = fit_ring(P, tol, s, sigma); out += [r, mirror_sub(r, ax)]; continue
        if (dx > 0).all() and any(math.hypot(2 * ax - c[0] - P.mean(0)[0], c[1] - P.mean(0)[1]) < 2 * s for c in lefts): continue
        n, left = len(P), dx < 0
        cut = [i for i in range(n) if left[i] != left[(i + 1) % n]]
        if len(cut) != 2:
            out.append(fit_ring(P, tol, s, sigma)); continue
        ia = next(i for i in cut if left[(i + 1) % n]); ib = next(i for i in cut if not left[(i + 1) % n])
        cross = lambda i: (lambda p, q: np.array([ax, p[1] + (q[1] - p[1]) * (ax - p[0]) / (q[0] - p[0])]))(P[i], P[(i + 1) % n])
        idx = [(ia + 1 + k) % n for k in range((ib - ia) % n)]
        Hf = np.vstack([cross(ia), P[idx], cross(ib)])
        full = np.vstack([Hf, (Hf[-2:0:-1] * [-1, 1]) + [2 * ax, 0]])
        m = len(Hf); cs = {i for i in corners_closed(full, s, sigma) if i < m}
        H = full[:m]
        tan = {}
        if 0 not in cs: tan[0] = (None, np.array([-1.0, 0.0]))
        if m - 1 not in cs: tan[m - 1] = (np.array([1.0, 0.0]), None)
        z = np.zeros_like(H)
        A, hi, ho, _ = reduce_safe((H, z, z.copy(), False), tol, cs | {0, m - 1}, None, tan, base=0)
        fx = lambda V: V * [-1, 1]
        k = len(A)
        RA = np.vstack([A, fx(A[k - 2:0:-1]) + [2 * ax, 0]])
        Rho = np.vstack([ho[:k - 1], fx(hi[k - 1:k]), fx(hi[k - 2:0:-1])])
        Rhi = np.vstack([fx(ho[:1]), hi[1:k], fx(ho[k - 2:0:-1])])
        out.append((RA, Rhi, Rho, True))
    return out


# ---------- fragment merge ----------

def rgb(h): return np.array([int(h[i:i + 2], 16) for i in (1, 3, 5)], float)


def shapes_of(el):
    """Split an element's subpaths into shapes (outer ring + the opposite-wound rings inside it)."""
    subs = el["subs"]
    if len(subs) == 1: return [[0]]
    polys = [ring(s, 4) for s in subs]
    area = [0.5 * float(np.sum(p[:, 0] * np.roll(p[:, 1], -1) - np.roll(p[:, 0], -1) * p[:, 1])) for p in polys]

    def inside(pt, poly):
        x, y = pt; xs, ys = poly[:, 0], poly[:, 1]; xs2, ys2 = np.roll(xs, -1), np.roll(ys, -1)
        hit = ((ys > y) != (ys2 > y)) & (x < (xs2 - xs) * (y - ys) / np.where(ys2 != ys, ys2 - ys, 1e-12) + xs)
        return hit.sum() % 2 == 1

    parent = {}
    for k in range(len(subs)):
        cands = [j for j in range(len(subs)) if j != k and (el.get("rule") == "evenodd" or area[j] * area[k] < 0) and abs(area[j]) > abs(area[k]) and inside(polys[k][0], polys[j])]
        if cands: parent[k] = min(cands, key=lambda j: abs(area[j]))
    return [[k] + [c for c, p in parent.items() if p == k] for k in range(len(subs)) if k not in parent]


def id_svg(head, items, box=None):
    vb = f'viewBox="{box[0]} {box[1]} {box[2]} {box[3]}"' if box else re.search(r'viewBox="[^"]*"', head).group(0)
    body = "".join(f'<path fill="#{k + 1:06x}"{f' fill-rule="{rule}"' if rule else ""} d="{emit(subs, 2)}"/>' for k, subs, rule in items)
    return f'<svg xmlns="http://www.w3.org/2000/svg" {vb}>{body}</svg>'


def id_map(svg, w, h):
    svg = svg.replace("<svg ", f'<svg width="{w}" height="{h}" preserveAspectRatio="none" ', 1)
    im = np.asarray(Image.open(io.BytesIO(bytes(resvg_py.svg_to_bytes(svg_string=svg, width=w, height=h, shape_rendering="crisp_edges")))).convert("RGBA")).astype(np.int64)
    out = np.full((h, w), -1); im = im[:h, :w]
    out[:im.shape[0], :im.shape[1]] = np.where(im[..., 3] > 127, (im[..., 0] << 16 | im[..., 1] << 8 | im[..., 2]) - 1, -1)
    return out


def bbox(subs):
    P = np.concatenate([s[0] for s in subs]); return P.min(0), P.max(0)


def inside(P, boxes):
    """Anchors inside any box (None = no limit)."""
    if not boxes: return None
    return np.any([(P[:, 0] >= x) & (P[:, 0] <= x + w) & (P[:, 1] >= y) & (P[:, 1] <= y + h) for x, y, w, h in boxes], 0)


def hits(subs, boxes):
    lo, hi = bbox(subs)
    return not boxes or any(lo[0] <= x + w and hi[0] >= x and lo[1] <= y + h and hi[1] >= y for x, y, w, h in boxes)


def shape_list(els):
    return [{"e": e, "subs": [el["subs"][k] for k in grp], "fill": el["fill"], "group": el["group"], "raw": el.get("raw"), "rule": el.get("rule"), "dead": False, "lock": el.get("lock", False)}
            for e, el in enumerate(els) for grp in ([list(range(len(el["subs"])))] if "raw" in el else shapes_of(el))]


def leaks(head, els, a, W, H):
    """Small visible islands of a big shape hemmed in by one near-tone neighbour (CIEDE2000 < --leak-de; a stray
    square of one purple inside another), found on a crisp ID render at --leak-zoom so sub-pixel ones count: each gets
    a fitted patch of that neighbour's colour drawn right above the island's owner, so nothing above it changes.
    High-contrast islands are left alone: patching them in the outline colour made slivers."""
    from scipy.ndimage import binary_dilation
    from skimage.measure import label as cc
    z = a.leak_zoom
    shapes = shape_list(els)
    ids = id_map(id_svg(head, [(k, sh["subs"], sh["rule"]) for k, sh in enumerate(shapes)]), W * z, H * z)
    comp = cc(ids + 1, connectivity=1, background=0)
    owner = np.full(comp.max() + 1, -1); owner[comp.ravel()] = ids.ravel()
    carea = np.bincount(comp.ravel())
    sarea = np.bincount(ids.ravel() + 1, minlength=len(shapes) + 1)[1:]
    pairs = np.concatenate([np.stack([comp[:, :-1].ravel(), ids[:, 1:].ravel(), comp[:, 1:].ravel()], 1),
                            np.stack([comp[:, 1:].ravel(), ids[:, :-1].ravel(), comp[:, :-1].ravel()], 1),
                            np.stack([comp[:-1].ravel(), ids[1:].ravel(), comp[1:].ravel()], 1),
                            np.stack([comp[1:].ravel(), ids[:-1].ravel(), comp[:-1].ravel()], 1)])
    pairs = pairs[(pairs[:, 0] != pairs[:, 2]) & (pairs[:, 0] > 0)]
    small = np.nonzero((carea < a.leak * z * z) & (carea > 0))[0]
    pairs = pairs[np.isin(pairs[:, 0], small)]
    keys, cnt = np.unique(pairs[:, 0] * (len(shapes) + 2) + pairs[:, 1] + 1, return_counts=True)
    nb = {}
    for key, c in zip(keys.tolist(), cnt.tolist()):
        ci, j = divmod(key, len(shapes) + 2); nb.setdefault(ci, {})[j - 1] = c
    after, report = {}, []
    for ci, d in nb.items():
        k = int(owner[ci]); j = max(d, key=d.get)
        if k < 0 or j < 0 or sarea[k] <= carea[ci] or d[j] < a.leak_share * sum(d.values()) or shapes[j]["fill"] == shapes[k]["fill"]: continue
        if deltaE_ciede2000(*rgb2lab(np.array([[rgb(shapes[k]["fill"]) / 255, rgb(shapes[j]["fill"]) / 255]]))[0]) >= a.leak_de: continue
        ys, xs = np.nonzero(comp == ci)
        if a.box and not inside(np.array([[xs.mean() / z, ys.mean() / z]]), a.box).all(): continue
        x0, y0, x1, y1 = max(xs.min() - 3, 0), max(ys.min() - 3, 0), xs.max() + 4, ys.max() + 4
        m = comp[y0:y1, x0:x1] == ci
        m = binary_dilation(m, iterations=z // 2 or 1) & (m | (ids[y0:y1, x0:x1] == j))
        subs = [(A / z + [x0 / z, y0 / z], hi / z, ho / z, c) for A, hi, ho, c in fit_mask(m, 0.5 * z, 0.5 * z, 1)]
        if not subs: continue
        after.setdefault(shapes[k]["e"], []).append({"group": shapes[k]["group"], "fill": shapes[j]["fill"], "subs": subs})
        report.append(f"leak    {shapes[k]['fill']} island {carea[ci] / z / z:.1f}px -> {shapes[j]['fill']} at {x0 // z},{y0 // z}")
    out = []
    for e, el in enumerate(els): out += [el] + after.get(e, [])
    els[:] = out
    return report


def merge(head, els, a, W, H, src=None):
    """src: the source in Lab (H, W, 3). A fold whose target colour is clearly worse than the shape's own on its
    visible pixels (mean CIEDE2000 up by more than --keep) is refused: that fragment draws real detail (a strap, a
    highlight, shading), not trace noise. A recoloured shape is locked, so two shapes never trade colours forever."""
    report = []
    for _ in range(8):
        shapes = shape_list(els)
        S = len(shapes)
        ids = id_map(id_svg(head, [(k, sh["subs"], sh["rule"]) for k, sh in enumerate(shapes)]), W, H)
        area = np.bincount(ids.ravel() + 1, minlength=S + 1)[1:]
        pad = np.pad(ids, 1, constant_values=-1)
        pairs = np.concatenate([np.stack([pad[:, :-1].ravel(), pad[:, 1:].ravel()], 1), np.stack([pad[:-1].ravel(), pad[1:].ravel()], 1)])
        pairs = pairs[pairs[:, 0] != pairs[:, 1]]
        keys, cnt = np.unique(np.concatenate([pairs, pairs[:, ::-1]]) @ [S + 2, 1] + 1, return_counts=True)
        border = {}
        for key, c in zip(keys.tolist(), cnt.tolist()):
            i, j = divmod(key, S + 2)
            if 0 <= i < S: border.setdefault(i, {})[j - 1] = c
        lab = rgb2lab(np.array([[rgb(sh["fill"]) / 255 for sh in shapes]]))[0]
        de = lambda i, j: float(deltaE_ciede2000(lab[i], lab[j]))
        changed = 0
        for k in map(int, np.argsort(area, kind="stable")):
            sh = shapes[k]
            if not hits(sh["subs"], a.box) or sh["lock"]: continue
            if area[k] == 0:
                sh["dead"] = True; changed += 1; report.append(f"hidden  {sh['fill']} at {bbox(sh['subs'])[0].astype(int).tolist()}"); continue
            nb = {j: c for j, c in border.get(k, {}).items() if j < 0 or not shapes[j]["dead"]}
            if not nb: continue
            thick = 2 * area[k] / sum(nb.values())
            target, why = None, None
            big = {j: c for j, c in nb.items() if j < 0 or area[j] > area[k]}  # fold into larger shapes only: no ping-pong
            if area[k] < a.speck:
                target = max(nb, key=nb.get); why = f"speck a={area[k]}"
            elif thick < a.thin and area[k] < a.thin_area:
                close = {j: c for j, c in big.items() if j >= 0 and de(k, j) < a.thin_de}
                if close: target = max(close, key=close.get); why = f"sliver a={area[k]} t={thick:.2f}"
            for tde, tarea in a.tone:
                if target is not None or area[k] >= tarea: continue
                close = {j: c for j, c in big.items() if j >= 0 and shapes[j]["fill"] != sh["fill"] and de(k, j) < tde}
                if close: target = max(close, key=close.get); why = f"tone a={area[k]} dE={de(k, target):.1f}"
            tfill = shapes[target]["fill"] if target is not None and target >= 0 else None
            if target is None or tfill == sh["fill"]: continue
            ys, xs = np.nonzero(ids == k)
            if src is not None and target >= 0 and area[k] >= 6:
                own, tgt = (float(deltaE_ciede2000(src[ys, xs], c[None]).mean()) for c in (lab[k], lab[target]))
                if tgt - own > a.keep:
                    sh["lock"] = True; report.append(f"keep    {why} {sh['fill']} (source dE {own:.1f} vs {tgt:.1f}) at {xs.min()},{ys.min()}"); continue
            x0, y0, x1, y1 = int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1
            under = [(j, s["subs"], s["rule"]) for j, s in enumerate(shapes[:k]) if not s["dead"] and hits(s["subs"], [(x0, y0, x1 - x0, y1 - y0)])]
            got = id_map(id_svg(head, under, (x0, y0, x1 - x0, y1 - y0)), x1 - x0, y1 - y0)[ys - y0, xs - x0]
            if np.mean([(shapes[j]["fill"] if j >= 0 else None) == tfill for j in got.tolist()]) >= 0.9: sh["dead"] = True; act = "delete"
            elif tfill is None: continue
            else: sh["fill"] = tfill; sh["lock"] = True; act = "recolor"
            report.append(f"{act:7s} {why} -> {tfill} at {x0},{y0} {x1 - x0}x{y1 - y0}"); changed += 1
        els[:] = []
        for sh in shapes:
            if sh["dead"]: continue
            if els and els[-1]["_e"] == sh["e"] and els[-1]["fill"] == sh["fill"] and els[-1]["lock"] == sh["lock"]: els[-1]["subs"] += sh["subs"]
            else: els.append({"group": sh["group"], "fill": sh["fill"], "subs": list(sh["subs"]), "_e": sh["e"], "rule": sh["rule"], "lock": sh["lock"], **({"raw": sh["raw"]} if sh["raw"] else {})})
        if not changed: break
    return report


def seams(ids, fills_lab, src_lab, z, r=2.0, near=7.0, side=0.3):
    """Open seams on an ID map rendered at z: pixels of a shape X with two other shapes within r px (X shows through
    between them) where the source has one of those two colours, C: within near dE of it and within side of the way
    from C to X (an anti-aliased edge pixel sits mid-way, so it never counts). -> (mask, C map)."""
    R = int(round(r * z)); h, w = ids.shape; big = len(fills_lab) + 1
    lo, hi = np.full(ids.shape, big), np.full(ids.shape, -1)
    pad = np.pad(ids, R, constant_values=-1)
    for dy in range(-R, R + 1):
        for dx in range(-R, R + 1):
            if dx * dx + dy * dy > R * R: continue
            o = pad[R + dy:R + dy + h, R + dx:R + dx + w]; other = (o != ids) & (o >= 0)
            lo = np.where(other, np.minimum(lo, o), lo); hi = np.where(other, np.maximum(hi, o), hi)
    ys, xs = np.nonzero((ids >= 0) & (lo < big) & (hi > lo))
    sp, X = src_lab[ys // z, xs // z], ids[ys, xs]
    da, db = (deltaE_ciede2000(sp, fills_lab[v]) for v in (lo[ys, xs], hi[ys, xs]))
    c = np.where(da < db, lo[ys, xs], hi[ys, xs]); dc = np.minimum(da, db)
    ok = (dc < near) & (dc < side * deltaE_ciede2000(fills_lab[X], fills_lab[c]))
    m = np.zeros(ids.shape, bool); C = np.full(ids.shape, -1)
    m[ys[ok], xs[ok]] = True; C[ys[ok], xs[ok]] = c[ok]
    return m, C


def to_path(subs, rule=None):
    import pathops
    P = pathops.Path(fillType=pathops.FillType.EVEN_ODD if rule == "evenodd" else pathops.FillType.WINDING)
    for A, hi, ho, closed in subs:
        n = len(A); P.moveTo(*A[0])
        for k in range(n if closed else n - 1):
            j = (k + 1) % n; c0, c1 = A[k] + ho[k], A[j] + hi[j]
            P.cubicTo(*c0, *c1, *A[j])
        P.close()
    return P


def from_path(P):
    """pathops Path -> subpaths (quadratics raised to cubics, lines as zero handles)."""
    subs, pts, hi, ho = [], [], [], []
    for verb, q in P.segments:
        q = [np.array(v, float) for v in q]
        if verb == "moveTo": pts, hi, ho = [q[0]], [np.zeros(2)], [np.zeros(2)]
        elif verb == "lineTo": ho[-1] = np.zeros(2); pts.append(q[0]); hi.append(np.zeros(2)); ho.append(np.zeros(2))
        elif verb in ("curveTo", "qCurveTo"):
            if verb == "qCurveTo": q = [pts[-1] + 2 / 3 * (q[0] - pts[-1]), q[1] + 2 / 3 * (q[0] - q[1]), q[1]]
            ho[-1] = q[0] - pts[-1]; pts.append(q[2]); hi.append(q[1] - q[2]); ho.append(np.zeros(2))
        elif verb in ("closePath", "endPath") and len(pts) > 1:
            if np.abs(pts[-1] - pts[0]).max() < 1e-6: hi[0] = hi[-1]; pts, hi, ho = pts[:-1], hi[:-1], ho[:-1]
            if len(pts) > 2: subs.append((np.array(pts), np.array(hi), np.array(ho), True))
            pts = []
    return subs


def nudge(subs, d):
    return [(A + [d, 0.7 * d], hi, ho, c) for A, hi, ho, c in subs]


def checked_op(head, run, expect, vb, w, h):
    """Skia's booleans misread paths whose edges coincide (vtracer's stacked shapes share them) and can return far more
    than the true result, e.g. a collar grown over the whole face (bearded-scholar r01). `run(d)` builds the op with its
    first input nudged by d px; the result must match `expect` (the raster it should equal, w x h over vb) within 3% +
    a few px, else the op is retried nudged (also when Skia raises), and given up (None) if no nudge agrees."""
    z = w / vb[2]; tol = 0.03 * expect.sum() + 4 * z * z
    import pathops
    for d in (0, 1e-4, -1e-4, 3e-4, -3e-4):
        try: new = from_path(run(d))
        except pathops.PathOpsError: continue  # Skia gave up on this nudge
        if new and ((id_map(id_svg(head, [(0, new, None)], vb), w, h) == 0) ^ expect).sum() <= tol: return new
    return None


def snap(head, els, a, W, H, src):
    """Make a shape A meet the edge of the shape X it sits on: where a thin strip of X (<= --snap px) shows between A
    and X's edge (or a shape above X) and the source does not show X's colour there (a sub-pixel strip is an
    anti-aliased blend in the source, so only a real visible band of X stops it), A grows a fitted patch over the strip,
    clipped EXACTLY to X's outline (skia-pathops), and absorbs it (union): A and X then share X's curve, so a fill and
    the outline beside it touch with no seam (owner, r04 m4)."""
    import pathops
    from scipy.ndimage import binary_dilation, binary_erosion
    z, g = a.zoom, a.snap; G = int(math.ceil(g * z)); report = []
    shapes = shape_list(els)
    ids = id_map(id_svg(head, [(k, sh["subs"], sh["rule"]) for k, sh in enumerate(shapes)]), W * z, H * z)
    fl = rgb2lab(np.array([[rgb(sh["fill"]) / 255 for sh in shapes]]))[0]
    yy, xx = np.mgrid[-G:G + 1, -G:G + 1]; disk = xx * xx + yy * yy <= G * G
    srcz = lambda y0, y1, x0, x1: src[np.arange(y0, y1)[:, None] // z, np.arange(x0, x1)[None] // z]
    for k, sh in enumerate(shapes):
        if sh["raw"] or not hits(sh["subs"], a.box): continue
        lo, hi_ = bbox(sh["subs"])
        x0, y0 = max(int(lo[0] * z) - G - 2, 0), max(int(lo[1] * z) - G - 2, 0)
        x1, y1 = min(int(math.ceil(hi_[0] * z)) + G + 3, W * z), min(int(math.ceil(hi_[1] * z)) + G + 3, H * z)
        crop = ids[y0:y1, x0:x1]; vis = crop == k
        if vis.sum() < 4 * z * z: continue
        cand = binary_dilation(vis, disk) & ~vis & (crop >= 0) & (crop < k)
        if not cand.any(): continue
        sc = srcz(y0, y1, x0, x1)
        dA = deltaE_ciede2000(sc, fl[k][None, None])
        ring_ = binary_dilation(vis, disk) & ~vis & (crop >= 0)
        X = int(np.bincount(crop[ring_]).argmax())  # the shape A sits on: most of what surrounds it
        if X < k:
            if shapes[X]["raw"] or shapes[X]["fill"] == sh["fill"]: continue
            if a.snap_tone and (min(fl[X][0], fl[k][0]) < 15 or deltaE_ciede2000(fl[k], fl[X]) > a.snap_tone): continue  # a shade of a fill, never line art (it grew brows)
            st = cand & (crop == X) & ~(deltaE_ciede2000(sc, fl[X][None, None]) < 0.5 * dA)  # the source does not show X there
            if a.box:
                gy, gx = np.mgrid[y0:y1, x0:x1] / z; st &= inside(np.stack([gx.ravel(), gy.ravel()], 1), a.box).reshape(st.shape)
            if st.sum() < a.snap_min * z * z: continue
            vb = (x0 / z, y0 / z, (x1 - x0) / z, (y1 - y0) / z)
            twin = np.isin(crop, [j for j in np.unique(crop[crop > X]) if j != k and deltaE_ciede2000(fl[j], fl[X]) < 3])
            ownX = (id_map(id_svg(head, [(0, shapes[X]["subs"], shapes[X]["rule"])], vb), x1 - x0, y1 - y0) == 0) | twin  # a same-colour shape above X is X
            edge = ~binary_erosion(np.pad(ownX, 1), disk)[1:-1, 1:-1] | binary_dilation((crop > X) & ~vis & ~twin, disk)
            st &= edge
            if st.sum() < a.snap_min * z * z: continue
            mk = st | (binary_dilation(st, disk) & (vis | ~ownX | (crop > X)))
            patch = [(A / z + [x0 / z, y0 / z], hi / z, ho / z, c) for A, hi, ho, c in fit_mask(mk, 0.5 * z, a.snap_sigma * z, z * z, z)]
            if not patch: continue
            pX = to_path(shapes[X]["subs"], shapes[X]["rule"])
            run = lambda d: pathops.op(to_path(nudge(sh["subs"], d), sh["rule"]), pathops.op(to_path(nudge(patch, d)), pX, pathops.PathOp.INTERSECTION, fix_winding=True), pathops.PathOp.UNION, fix_winding=True)
            onlyX = id_map(id_svg(head, [(0, shapes[X]["subs"], shapes[X]["rule"])], vb), x1 - x0, y1 - y0) == 0
            expect = vis | (id_map(id_svg(head, [(0, sh["subs"], sh["rule"])], vb), x1 - x0, y1 - y0) == 0) | ((id_map(id_svg(head, [(0, patch, None)], vb), x1 - x0, y1 - y0) == 0) & onlyX)
            new = checked_op(head, run, expect, vb, x1 - x0, y1 - y0)
            if new is None: report.append(f"snap    {sh['fill']}: skipped, the boolean disagreed with the raster at {x0 // z},{y0 // z}")
            if new:  # pathops splits curves at every crossing: CurveReduce the union at --snap-tol
                sh["subs"], sh["rule"] = [reduce_safe(s, a.snap_tol) for s in new] if a.snap_tol > 0 else new, None
                report.append(f"snap    {sh['fill']} -> edge of {shapes[X]['fill']}: {st.sum() / z / z:.1f}px at {x0 // z},{y0 // z}")
    els[:] = []
    for sh in shapes:
        if els and els[-1]["_e"] == sh["e"] and els[-1]["fill"] == sh["fill"] and els[-1]["rule"] == sh["rule"]: els[-1]["subs"] += sh["subs"]
        else: els.append({"group": sh["group"], "fill": sh["fill"], "subs": list(sh["subs"]), "_e": sh["e"], "rule": sh["rule"], **({"raw": sh["raw"]} if sh["raw"] else {})})
    return report


def contain(head, els, a, W, H, src):
    """Keep a shading piece A inside the fill X it shades (owner, r05 m3): where A spills past where X shows (X's
    outline, or the walls of the shapes drawn over X: a stroke's channel, owner r06 m1) and what lies under the spill
    matches the source at least as well as A does, A is clipped to that region exactly (skia-pathops)."""
    import pathops
    z = a.zoom; report = []
    shapes = shape_list(els)
    ids = id_map(id_svg(head, [(k, sh["subs"], sh["rule"]) for k, sh in enumerate(shapes)]), W * z, H * z)
    fl = rgb2lab(np.array([[rgb(sh["fill"]) / 255 for sh in shapes]]))[0]
    srcz = lambda y0, y1, x0, x1: src[np.arange(y0, y1)[:, None] // z, np.arange(x0, x1)[None] // z]
    for k, sh in enumerate(shapes):
        if sh["raw"] or not hits(sh["subs"], a.box): continue
        lo, hi_ = bbox(sh["subs"])
        x0, y0 = max(int(lo[0] * z) - 2, 0), max(int(lo[1] * z) - 2, 0)
        x1, y1 = min(int(math.ceil(hi_[0] * z)) + 3, W * z), min(int(math.ceil(hi_[1] * z)) + 3, H * z)
        vb = (x0 / z, y0 / z, (x1 - x0) / z, (y1 - y0) / z)
        own = id_map(id_svg(head, [(0, sh["subs"], sh["rule"])], vb), x1 - x0, y1 - y0) == 0
        under = id_map(id_svg(head, [(j, s["subs"], s["rule"]) for j, s in enumerate(shapes[:k])], vb), x1 - x0, y1 - y0)
        if not (own & (under >= 0)).any(): continue
        X = int(np.bincount(under[own & (under >= 0)]).argmax())
        if shapes[X]["raw"] or deltaE_ciede2000(fl[k], fl[X]) > a.snap_tone: continue
        R = own & (under != X) & (ids[y0:y1, x0:x1] == k) & (under >= 0)  # visible spill onto anything but X (a quarter pixel shows at zoom)
        if R.sum() < z * z / 4: continue
        sc = srcz(y0, y1, x0, x1)[R]
        dA = deltaE_ciede2000(sc, np.broadcast_to(fl[k], sc.shape)).mean()
        dU = deltaE_ciede2000(sc, fl[under[R]]).mean()
        wall = (under[R] > X).mean() > 0.5  # the spill lies on the walls of X's channel (a stroke drawn as a gap between fills)
        if dU > dA + (JND if wall else 1): continue  # a source tie within a JND goes to the channel: tones of a stroke stay aligned with it (owner r06 m1)
        cut = [j for j in range(X + 1, k) if not shapes[j]["raw"] and hits(shapes[j]["subs"], [vb]) and deltaE_ciede2000(fl[j], fl[X]) >= 3]
        def run(d):  # where X shows under A: X minus what lies between them (a stroke's channel)
            clip = to_path(nudge(shapes[X]["subs"], d), shapes[X]["rule"])
            for j in cut: clip = pathops.op(clip, to_path(shapes[j]["subs"], shapes[j]["rule"]), pathops.PathOp.DIFFERENCE, fix_winding=True)
            return pathops.op(to_path(nudge(sh["subs"], -d), sh["rule"]), clip, pathops.PathOp.INTERSECTION, fix_winding=True)
        expect = own & (id_map(id_svg(head, [(0, shapes[X]["subs"], shapes[X]["rule"])] + [(1, shapes[j]["subs"], shapes[j]["rule"]) for j in cut], vb), x1 - x0, y1 - y0) == 0)
        new = checked_op(head, run, expect, vb, x1 - x0, y1 - y0)
        if new is None: report.append(f"contain {sh['fill']}: skipped, the boolean disagreed with the raster at {x0 // z},{y0 // z}")
        if new:
            sh["subs"], sh["rule"] = [reduce_safe(s, a.snap_tol) for s in new] if a.snap_tol > 0 else new, None
            report.append(f"contain {sh['fill']} inside {shapes[X]['fill']}: {R.sum() / z / z:.1f}px spill at {x0 // z},{y0 // z}")
    els[:] = []
    for sh in shapes:
        if els and els[-1]["_e"] == sh["e"] and els[-1]["fill"] == sh["fill"] and els[-1]["rule"] == sh["rule"]: els[-1]["subs"] += sh["subs"]
        else: els.append({"group": sh["group"], "fill": sh["fill"], "subs": list(sh["subs"]), "_e": sh["e"], "rule": sh["rule"], **({"raw": sh["raw"]} if sh["raw"] else {})})
    return report


def src_rgb(path):
    from svgtool import BG
    im = Image.open(path).convert("RGBA")
    return np.asarray(Image.alpha_composite(Image.new("RGBA", im.size, BG + (255,)), im).convert("RGB"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src"); ap.add_argument("dst")
    ap.add_argument("--tol", type=float, default=1.0)
    ap.add_argument("--speck", type=int, default=12); ap.add_argument("--thin", type=float, default=1.25); ap.add_argument("--thin-area", type=int, default=60); ap.add_argument("--thin-de", type=float, default=20)
    ap.add_argument("--tone", action="append", type=lambda s: tuple(map(float, s.split(":"))), help="DE:AREA tier (repeatable; default 6:60 and 1.5:600)")
    ap.add_argument("--box", action="append", default=[], type=lambda s: tuple(map(float, s.split(","))))
    ap.add_argument("--cut", action="append", default=[], type=lambda s: tuple(map(float, s.split(","))), help="x,y,w,h[,L]: drop subpaths wholly inside (only fills darker than lum L when given; repeatable)")
    ap.add_argument("--drop", action="append", default=[], help="E or E.i: drop path element E (or its subpath i), numbered as --list prints them (repeatable)")
    ap.add_argument("--list", action="store_true", help="print every subpath (element.index fill bbox) and exit")
    ap.add_argument("--leak", type=float, default=0, help="patch visible islands under this many px (try 12)")
    ap.add_argument("--leak-share", type=float, default=0.6); ap.add_argument("--leak-de", type=float, default=8); ap.add_argument("--leak-zoom", type=int, default=4)
    ap.add_argument("--src", dest="source", help="source PNG: merges that would erase detail the source shows are refused (--keep)")
    ap.add_argument("--keep", type=float, default=3.0, help="refuse a fold that raises the source dE of the shape's pixels by more than this")
    ap.add_argument("--snap", type=float, default=0, help="with --src, after reduce: close strips up to this many px between a shape and the edge it sits against (try 2)")
    ap.add_argument("--snap-min", type=float, default=2.0); ap.add_argument("--zoom", type=int, default=4)
    ap.add_argument("--contain", action="store_true", help="with --src: clip a shading piece to the fill it shades where its spill matches the source no better")
    ap.add_argument("--snap-sigma", type=float, default=1.0, help="blur (px) of the strip mask before fitting the snap patch; the strip follows source pixel steps, so too little leaves teeth")
    ap.add_argument("--snap-tol", type=float, default=0.5, help="CurveReduce tolerance for a snapped shape (the union adds anchors)")
    ap.add_argument("--snap-tone", type=float, default=20, help="snap only a shade of the fill it sits on (CIEDE2000 <= this; neither may be line art, L* < 15); 0 = any")
    ap.add_argument("--prec", type=int, default=1); ap.add_argument("--report", action="store_true")
    a = ap.parse_args()
    a.tone = a.tone if a.tone is not None else [(6, 60), (1.5, 600)]
    head, els, groups = load(a.src)
    W, H = [int(round(float(v))) for v in re.search(r'viewBox="([^"]*)"', head).group(1).split()[2:]]
    if a.list:
        for e, el in enumerate(els):
            for i, sub in enumerate(el["subs"]): print(f"{e}.{i} {el['fill']} {sub[0].min(0).round().astype(int).tolist()} {sub[0].max(0).round().astype(int).tolist()}")
        return
    drop = {tuple(map(int, d.split("."))) if "." in d else (int(d), None) for d in a.drop}
    for e, el in enumerate(els):
        if (e, None) in drop: el["subs"] = []
        else: el["subs"] = [sub for i, sub in enumerate(el["subs"]) if (e, i) not in drop]
    n0 = sum(len(s[0]) for e in els for s in e["subs"]); p0 = sum(len(e["subs"]) for e in els)
    for e in els:  # --cut: drop old fragments wholly inside a box (a redrawn feature replaces them)
        if a.cut and "raw" not in e:
            lum = rgb(e["fill"]) @ [0.299, 0.587, 0.114]
            e["subs"] = [s for s in e["subs"] if not any(inside(s[0], [b[:4]]).all() and (len(b) < 5 or lum < b[4]) for b in a.cut)]
    lab = rgb2lab(src_rgb(a.source) / 255) if a.source else None
    rep = merge(head, els, a, W, H, lab) if (a.speck or a.thin or any(t[0] for t in a.tone)) else []
    if a.leak: rep += leaks(head, els, a, W, H)
    if a.tol > 0:
        for e in els:
            if "raw" not in e: e["subs"] = [reduce_safe(s, a.tol, allow=inside(s[0], a.box)) if hits([s], a.box) else s for s in e["subs"]]
    if a.contain and lab is not None: rep += contain(head, els, a, W, H, lab)
    if a.snap and lab is not None: rep += snap(head, els, a, W, H, lab)
    if a.report: print("\n".join(rep))
    n = write(a.dst, head, els, groups, a.prec)
    n1 = sum(len(s[0]) for e in els for s in e["subs"]); p1 = sum(len(e["subs"]) for e in els)
    print(f"merge: {len(rep)} folds; shapes {p0} -> {p1}; anchors {n0} -> {n1}; {n} elements; {len(open(a.dst).read())} B")


if __name__ == "__main__":
    main()
