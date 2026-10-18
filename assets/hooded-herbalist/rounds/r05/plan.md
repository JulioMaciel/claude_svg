# r05 plan

Owner's 10 marks on r04/a3 (rounds/r04/marks/). They like a3's simplification level; the marks are what it lost or
got wrong. N = 4: two simplification levels (r04 a3's and a2's) x the seam snap limited to the m4 box or over the
whole image (m4: "this issue occurs on all image").

Causes and tool fixes:
- m1 straps painted black, m3 collarbone shading merged into the skin, m10 tassel lighting removed: merge folded
  source-backed shading. `simplify.py --src source.png`: a fold that makes the shape's visible pixels further from the
  source (mean CIEDE2000 up by > `--keep` 3) is refused; a recoloured shape is locked (no ping-pong).
- m2 pendant right corners rounded: the 45 deg corner rule misses a blunt polygon corner. Polygon corners (svg-editor's
  CORNER_RUN, generalised): > 35 deg between two straight 8 px runs; blur-rounded corners sharpened to where their legs
  meet. Also fixed: `--fit` contours were offset -0.5 px (find_contours index space).
- m4 skin shading not meeting the outline: `simplify.py --snap 1.5`: a thin strip of the fill a shape sits on, between
  it and that fill's edge, is absorbed into the shape, clipped exactly to the edge (skia-pathops), so both share one
  curve. Only shades of a fill (`--snap-tone` 20, neither L* < 15): on line art it grew the eyes and brows into the
  skin. a1/a2 snap only the m4 box and its mirror; a3/a4 snap everywhere (43 / 47 pieces).
- m5 eyebrow end: `trace.py --smooth x,y` (no corner near that point).
- m6 stray black rectangles: dropped (`simplify.py --drop`), the hair parting redrawn (skin peak + black strand).
- m7 knot ball, m8 V-neck: `trace.py --mirror auto` (mask averaged with its mirror, half fitted and reflected; axis
  found from the source). Ball keeps its top light and bottom shadow (`--levels 78,92 --base`).
- m9 flaw under the pendant tip: the old black frame spilled into the dress. Pendant redrawn: dress around it, plate,
  left bevel, frame and rune, all but the bevel mirrored about x = 244.
- New check `tools/audit.py` (gap / extra / lost / asym / box over the whole image). Its gap list is noisy (~250,
  mostly harmless); extra/lost/asym are the useful part. Top remaining finds are older: jaw outline drift at 263,357,
  the dress bottom edge at 232,848.

Attempts:
- a1: r04 a1's redraws regenerated + r05 redraws, simplified at r04 a3's level with the source guard, snap at m4: 34.2 KB.
- a2: same at r04 a2's level (tol 1): 37.0 KB.
- a3: a1's pre-snap file with the whole-image snap: 38.6 KB (snapped shapes CurveReduced at 0.5).
- a4: a2's with the whole-image snap: 42.8 KB.

Commands: `patches.sh` (every trace) and `build.sh` (compose / drop / simplify / snap) in this folder.
