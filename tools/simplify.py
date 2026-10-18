#!/usr/bin/env python3
"""Make a traced SVG read as designed shapes instead of pixel-faithful fragments. Two passes, ported from
svg-editor (.claude/docs/SIMPLIFY.md, features/curve_reduce.gd, .claude/docs/RASTER_TRACE.md):

1. merge -- a crisp ID-buffer render gives every shape's VISIBLE pixels. Specks (visible area < --speck) and
   slivers (2*area/perimeter < --thin) fold into the neighbour they share the longest border with; near tones
   (--tone DE:AREA tiers: CIEDE2000 < DE and visible area < AREA) fold into the longest-border LARGER neighbour
   among the close tones (small fragments of one stroke merge; big shading bands stay).
   A folded shape is deleted when what lies under it already has the target colour, recoloured otherwise.
2. reduce -- CurveReduce per subpath: anchors are removed cheapest-first from a heap; tangents are fixed once
   from the original geometry (smooth anchors share one, corners past 45 deg keep both sides); a corner costs at
   least its shorter leg, so real corners survive; each candidate is a Graphics Gems least-squares cubic along
   those tangents, costed by its TRUE max deviation from the original curve. Kept anchors never move. Flat
   results become `l`; a ring that gains self-crossings retries at 1/2 and 1/4 tolerance, else stays as it was.

  python3 tools/simplify.py <in.svg> <out.svg> [--tol 1] [--speck 12] [--thin 1.25] [--thin-area 60] [--thin-de 20]
                            [--tone 6:60 --tone 1.5:600] [--box x,y,w,h ...] [--cut x,y,w,h ...] [--prec 1] [--report]

Units are viewBox px. --tol 0 skips reduce, --speck 0 --thin 0 --tone 0:0 skips merge. --box (repeatable) limits both
passes to shapes whose bbox meets a box, and reduce to the anchors inside it (local straightening at a high --tol).
--cut x,y,w,h[,L] drops subpaths wholly inside a box (only fills with lum < L) first, for a feature redrawn with `trace.py --fit`.
Groups (<g id>) are kept; fills move onto the paths.
"""
import argparse, heapq, io, math, re

import numpy as np
import resvg_py
from PIL import Image
from skimage.color import deltaE_ciede2000, rgb2lab

TOK = re.compile(r"[MmLlHhVvCcZz]|-?(?:\d+\.?\d*|\.\d+)(?:e-?\d+)?")
CORNER_DEG, DENSE, MAX_EV, NEWTON, RETRY = 45.0, 24, 128, 2, (1.0, 0.5, 0.25)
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


def raw_tangents(A, hi, ho, closed, ev, L=3.0):
    """Per anchor (in, out) forward unit tangents: the handle when it is long enough to trust, else a secant to the
    curve point L px away, walking across short segments (traced data has 1 px segments and integer handles)."""
    n, nseg = len(A), len(ev)

    def walk(i, fwd):
        pts, k = [A[i]], i
        for _ in range(nseg):
            if not fwd and not closed and k == 0 or fwd and not closed and k == n - 1: break
            seg = ev[k] if fwd else ev[(k - 1) % n][::-1]
            pts.append(seg[1:]); k = (k + (1 if fwd else -1)) % n
            if math.hypot(*(A[k] - A[i])) >= L: break
        return secant(np.vstack(pts), L)

    out = []
    for i in range(n):
        ri = (unit(-hi[i]) if math.hypot(*hi[i]) >= 4 else neg(walk(i, False))) if closed or i > 0 else None
        ro = (unit(ho[i]) if math.hypot(*ho[i]) >= 4 else walk(i, True)) if closed or i < n - 1 else None
        out.append((ri, ro))
    return out


def turn(ri, ro):
    return 180.0 if ri is None or ro is None else math.degrees(math.acos(np.clip(ri @ ro, -1, 1)))


def reduce(sub, tol, corners=None, allow=None):
    """CurveReduce. corners=None classifies anchors by CORNER_DEG; a given set is used instead and pinned.
    allow (bool per anchor) limits which anchors may go."""
    A, hi, ho, closed = sub
    n = len(A); min_n = 3 if closed else 2
    if n <= min_n or tol <= 0: return sub
    nseg = n if closed else n - 1
    ev = {k: bez(A[k], A[k] + ho[k], A[(k + 1) % n] + hi[(k + 1) % n], A[(k + 1) % n]) for k in range(nseg)}
    t_in, t_out, corner = [None] * n, [None] * n, set()
    for i, (ri, ro) in enumerate(raw_tangents(A, hi, ho, closed, ev)):
        if (i in corners) if corners is not None else turn(ri, ro) > CORNER_DEG:
            corner.add(i); t_in[i], t_out[i] = ri, ro
        else:
            t_in[i] = t_out[i] = unit(ri + ro) if ri is not None and ro is not None and unit(ri + ro) is not None else (ro if ro is not None else ri)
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


def reduce_safe(sub, tol, corners=None, allow=None):
    base = crossings(ring(sub, 4), sub[3])
    for f in RETRY:
        r = reduce(sub, tol * f, corners, allow)
        if len(r[0]) == len(sub[0]) or crossings(ring(r, 4), r[3]) <= base: return r
    return sub


def fit_mask(mask, tol, sigma=0.7, min_area=12, corner_px=4.0):
    """Binary mask -> clean subpaths (RASTER_TRACE ring fit): sub-pixel contours of the blurred mask, real corners
    (turn > CORNER_DEG between secants corner_px long, strongest within corner_px) pinned, the rest CurveReduced."""
    from scipy.ndimage import gaussian_filter
    from skimage.measure import find_contours
    f = gaussian_filter(np.pad(mask, 2).astype(float), sigma) if sigma else np.pad(mask, 2).astype(float)
    subs = []
    for c in find_contours(f, 0.5):
        P = c[:-1, ::-1] - 2  # (x, y), drop the repeated closing point
        if len(P) < 4 or abs(0.5 * np.sum(P[:, 0] * np.roll(P[:, 1], -1) - np.roll(P[:, 0], -1) * P[:, 1])) < min_area: continue
        n, z = len(P), np.zeros_like(P)
        ev = {k: np.array([P[k], P[(k + 1) % n]]) for k in range(n)}
        tw = np.array([turn(ri, ro) for ri, ro in raw_tangents(P, z, z, True, ev, corner_px)])
        arc = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(np.vstack([P, P[:1]]), axis=0).T))])
        corners = set()
        for i in np.nonzero(tw > CORNER_DEG)[0]:
            d = np.abs(arc[:-1] - arc[i]); d = np.minimum(d, arc[-1] - d)
            if tw[i] >= tw[d <= corner_px].max(): corners.add(int(i))
        subs.append(reduce_safe((P, z, z.copy(), True), tol, corners))
    return subs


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
    im = np.asarray(Image.open(io.BytesIO(bytes(resvg_py.svg_to_bytes(svg_string=svg, width=w, height=h, shape_rendering="crisp_edges")))).convert("RGBA")).astype(np.int64)
    return np.where(im[..., 3] > 127, (im[..., 0] << 16 | im[..., 1] << 8 | im[..., 2]) - 1, -1)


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
    return [{"e": e, "subs": [el["subs"][k] for k in grp], "fill": el["fill"], "group": el["group"], "raw": el.get("raw"), "rule": el.get("rule"), "dead": False}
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


def merge(head, els, a, W, H):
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
            if not hits(sh["subs"], a.box): continue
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
            x0, y0, x1, y1 = int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1
            under = [(j, s["subs"], s["rule"]) for j, s in enumerate(shapes[:k]) if not s["dead"] and hits(s["subs"], [(x0, y0, x1 - x0, y1 - y0)])]
            got = id_map(id_svg(head, under, (x0, y0, x1 - x0, y1 - y0)), x1 - x0, y1 - y0)[ys - y0, xs - x0]
            if np.mean([(shapes[j]["fill"] if j >= 0 else None) == tfill for j in got.tolist()]) >= 0.9: sh["dead"] = True; act = "delete"
            elif tfill is None: continue
            else: sh["fill"] = tfill; act = "recolor"
            report.append(f"{act:7s} {why} -> {tfill} at {x0},{y0} {x1 - x0}x{y1 - y0}"); changed += 1
        els[:] = []
        for sh in shapes:
            if sh["dead"]: continue
            if els and els[-1]["_e"] == sh["e"] and els[-1]["fill"] == sh["fill"]: els[-1]["subs"] += sh["subs"]
            else: els.append({"group": sh["group"], "fill": sh["fill"], "subs": list(sh["subs"]), "_e": sh["e"], "rule": sh["rule"], **({"raw": sh["raw"]} if sh["raw"] else {})})
        if not changed: break
    return report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src"); ap.add_argument("dst")
    ap.add_argument("--tol", type=float, default=1.0)
    ap.add_argument("--speck", type=int, default=12); ap.add_argument("--thin", type=float, default=1.25); ap.add_argument("--thin-area", type=int, default=60); ap.add_argument("--thin-de", type=float, default=20)
    ap.add_argument("--tone", action="append", type=lambda s: tuple(map(float, s.split(":"))), help="DE:AREA tier (repeatable; default 6:60 and 1.5:600)")
    ap.add_argument("--box", action="append", default=[], type=lambda s: tuple(map(float, s.split(","))))
    ap.add_argument("--cut", action="append", default=[], type=lambda s: tuple(map(float, s.split(","))), help="x,y,w,h[,L]: drop subpaths wholly inside (only fills darker than lum L when given; repeatable)")
    ap.add_argument("--leak", type=float, default=0, help="patch visible islands under this many px (try 12)")
    ap.add_argument("--leak-share", type=float, default=0.6); ap.add_argument("--leak-de", type=float, default=8); ap.add_argument("--leak-zoom", type=int, default=4)
    ap.add_argument("--prec", type=int, default=1); ap.add_argument("--report", action="store_true")
    a = ap.parse_args()
    a.tone = a.tone if a.tone is not None else [(6, 60), (1.5, 600)]
    head, els, groups = load(a.src)
    W, H = [int(round(float(v))) for v in re.search(r'viewBox="([^"]*)"', head).group(1).split()[2:]]
    n0 = sum(len(s[0]) for e in els for s in e["subs"]); p0 = sum(len(e["subs"]) for e in els)
    for e in els:  # --cut: drop old fragments wholly inside a box (a redrawn feature replaces them)
        if a.cut and "raw" not in e:
            lum = rgb(e["fill"]) @ [0.299, 0.587, 0.114]
            e["subs"] = [s for s in e["subs"] if not any(inside(s[0], [b[:4]]).all() and (len(b) < 5 or lum < b[4]) for b in a.cut)]
    rep = merge(head, els, a, W, H) if (a.speck or a.thin or any(t[0] for t in a.tone)) else []
    if a.leak: rep += leaks(head, els, a, W, H)
    if a.tol > 0:
        for e in els:
            if "raw" not in e: e["subs"] = [reduce_safe(s, a.tol, allow=inside(s[0], a.box)) if hits([s], a.box) else s for s in e["subs"]]
    if a.report: print("\n".join(rep))
    n = write(a.dst, head, els, groups, a.prec)
    n1 = sum(len(s[0]) for e in els for s in e["subs"]); p1 = sum(len(e["subs"]) for e in els)
    print(f"merge: {len(rep)} folds; shapes {p0} -> {p1}; anchors {n0} -> {n1}; {n} elements; {len(open(a.dst).read())} B")


if __name__ == "__main__":
    main()
