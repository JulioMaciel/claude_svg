# r06 plan

Owner's 14 marks on r05/a4 (rounds/r05/marks/), ranking a4 > a2 >> a1, a3. N = 2: a1 keeps a4's simplify level
(tol 1); a2 tries a stronger reduce only (tol 1.5, merge tiers unchanged), since r05's a1/a3 changed both at once.

Tool changes (`tools/simplify.py`):
- `--contain` (m3): a shading piece spilling past the outline of the fill it shades is clipped to it (skia-pathops)
  where what lies under the spill matches the source at least as well. Runs before `--snap`.
- snap: a same-colour shape drawn above the fill counts as that fill (m13's lobe grew against the redrawn skin peak);
  the strip mask is blurred 1 px before fitting (`--snap-sigma`), since it follows source pixel steps and left teeth (m12).

Redraws (patches/, `patches.sh`):
- m1, m2: neck V as one mirrored set about x = 244.5: grey shirt, centre shade band, both cords, both dress gaps.
- m7, m8, m9: belt rope right of the ball (base + one shadow level, fit 1.2, rounded ends).
- m10: tassel tip (base + shadow, tips meet).
- m13: hair-parting skin peak traced from skin only (lum > 188); r05's took the shade under it and rounded the box cut.
- m14: dark hair blob dropped.
- m4, m5, m6, m11, m12, m14: local CurveReduce at tol 3 inside each mark and its mirror spot.

Not fixed: m5/m6 junction lumps where the cape outline meets the dress seam line; they are the cape and dress fills'
corners, not anchors a reduce can remove; they need those junctions redrawn.

Commands: `patches.sh`, `build.sh` (from r05's pre-simplify c2, see rounds/r05/build.sh).
