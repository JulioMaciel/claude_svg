# r04 plan

Owner's 8 marks on r03/a5 (rounds/r03/marks/) share one cause: the trace copies pixels instead of drawing the
feature. Wobbly or notched edges (m1 dress seam, m4 cape notch, m6 eye), fragments of near colours (m2 purple blob,
m7 lid highlight, m8 eyebrow), a blobby wedge tip (m3) and a pixel-amplified leaf (m5). At vector zoom (how the
viewer shows it) every one is visible; at 1x most are not, so this round is judged from zoomed vector renders.

Techniques ported from svg-editor (SIMPLIFY.md, curve_reduce.gd, RASTER_TRACE.md):
- `tools/simplify.py` reduce: CurveReduce (heap, fixed tangents, 45 deg corners with leg guard, Graphics Gems fit,
  true max deviation, flat -> `l`, self-crossing retry 1, 1/2, 1/4).
- `tools/simplify.py` merge: ID-buffer visible areas; specks, slivers and near-tone fragments fold into the
  longest-border larger neighbour (RASTER_TRACE's small/thin component merge), plus near-tone island patches.
- `tools/trace.py --fit`: a feature as ONE shape, sub-pixel contour of the blurred mask, real corners pinned,
  CurveReduce (RASTER_TRACE ring fit). `--seed` picks the feature, `--erode` gives an outlined feature its inner fill.

Redrawn features (patches/, all `--fit 0.6..0.8`):
- m5 leaf: two shapes, dark silhouette + one olive body whose gaps are the veins (old leaf groups dropped).
- m6/m8/m7: both eyes (dark + iris crescent), both eyebrows (outline + inner fill), both lid highlights: the left
  side done too so the face stays consistent. Old fragments removed with `simplify.py --cut`.
- m2/m3: both grey shirt wedges as single shapes (sharp apex kept as a pinned corner).
- m1: dress seam line redrawn at source width, plus the dress and shadow next to it.
- m4: local CurveReduce at tol 2 on the anchors inside the mark (and inside m1).

Attempts:
- a1: a5 + the redraws above; everything else untouched (53.7 KB).
- a2: a1 + whole-image simplify (merge, tol 1, near-tone island patches): 34 KB, ~60% fewer anchors.
- a3: a1 + stronger simplify (tol 1.5, tone 8:120 + 2:900, speck 16): 30 KB; some hood shading thins.

Commands (S = scratchpad copy of patches/):
```
compose.py r03/a5.svg b1 --drop 248 --drop 249 --insert 247:lf_out --insert 247:lf_body
simplify.py b1 b2 --tol 0 --speck 0 --thin 0 --tone 0:0 --cut 266,202,72,27,120 --cut 148,202,74,28,120 \
  --cut 274,222,30,20 --cut 184,220,32,22 --cut 272,226,70,60,60 --cut 146,226,70,60,60 --cut 279,540,32,38 --cut 180,540,32,37
simplify.py b2 b2r --speck 0 --thin 0 --tone 0:0 --tol 2 --box 318,640,24,32 --box 274,490,14,14
compose.py b2r a1 --append f_lidR f_lidL f_browR f_browRi f_browL f_browLi f_eyeR f_eyeRi f_eyeL f_eyeLi p_dress p_dshade p_dline p_wedgeR p_wedgeL
simplify.py a1 a2 --tol 1 --leak 12
simplify.py a1 a3 --tol 1.5 --leak 12 --tone 8:120 --tone 2:900 --speck 16
```
