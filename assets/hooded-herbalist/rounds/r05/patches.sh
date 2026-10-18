#!/bin/bash
# r05 patches: the r04 redraws regenerated with the fixed fit (half-pixel offset, corner rule) + the r05 redraws
set -e
cd "$(dirname "$0")/../../../.."
T="python3 tools/trace.py hooded-herbalist"; P=assets/hooded-herbalist/rounds/r05/patches; P4=assets/hooded-herbalist/rounds/r04/patches
$T --expr "lum < 108" --box 262,200,339,230 --seed 300,214 --fill-holes --fit 0.6 --smooth 273,225 --fill "#0e0a08" > $P/f_browR.txt
$T --expr "lum < 108" --box 262,200,339,230 --seed 300,214 --fill-holes --erode 2 --fit 0.6 --smooth 273,225 --smooth 276,222 --fill auto > $P/f_browRi.txt
$T --expr "lum < 108" --box 150,198,224,230 --seed 185,214 --fill-holes --fit 0.6 --smooth 215,225 --fill "#0e0a08" > $P/f_browL.txt
$T --expr "lum < 108" --box 150,198,224,230 --seed 185,214 --fill-holes --erode 2 --fit 0.6 --smooth 215,225 --smooth 212,222 --fill auto > $P/f_browLi.txt
$T --expr "lum < 108" --box 268,224,345,290 --seed 305,262 --fill-holes --fit 0.6 --fill "#0e0907" > $P/f_eyeR.txt
$T --expr "(lum >= 14) & (lum < 30)" --box 268,224,345,290 --seed 305,270 --fit 0.6 --fill auto > $P/f_eyeRi.txt
$T --expr "lum < 108" --box 140,224,220,290 --seed 185,262 --fill-holes --fit 0.6 --fill "#0e0907" > $P/f_eyeL.txt
$T --expr "(lum >= 14) & (lum < 30)" --box 140,224,220,290 --seed 185,270 --fit 0.6 --fill auto > $P/f_eyeLi.txt
$T --expr "(lum < 190) & (r - b > 108) & (lum > 100)" --box 272,220,304,244 --fit 0.6 --fill auto > $P/f_lidR.txt
$T --expr "(lum < 190) & (r - b > 108) & (lum > 100)" --box 182,220,216,244 --fit 0.6 --fill auto > $P/f_lidL.txt
$T --expr "lum >= 45" --box 312,634,342,672 --seed 320,650 --fit 0.6 --fill "#49292d" > $P/p_dress.txt
$T --expr "(lum >= 25) & (lum < 45)" --box 312,634,342,672 --seed 316,668 --fit 0.6 --fill "#402326" > $P/p_dshade.txt
$T --expr "lum < 25" --box 316,596,350,671 --seed 335,640 --fit 0.6 --fill "#0e0a08" > $P/p_dline.txt
W="(lum > 40) & (lum < 110) & (r - b > 8) & (r - b < 36) & (g > b)"
$T --expr "$W" --box 178,538,212,578 --seed 201,552 --fit 0.6 --fit-sigma 0.5 --open 0 --fill "#4e443a" > $P/p_wedgeL.txt
$T --expr "$W" --box 276,538,312,578 --seed 292,560 --fit 0.6 --fit-sigma 0.5 --open 0 --fill "#51463d" > $P/p_wedgeR.txt
# r04's leaf has no recorded trace command: its paths, shifted by the half pixel the old fit lost
python3 - <<'PY'
import re, sys; sys.path.insert(0, "tools")
import numpy as np
from simplify import subpaths, emit
for f in ("lf_out", "lf_body"):
    t = open(f"assets/hooded-herbalist/rounds/r04/patches/{f}.txt").read()
    t = re.sub(r'd="([^"]*)"', lambda m: 'd="' + emit([(A + 0.5, hi, ho, c) for A, hi, ho, c in subpaths(m.group(1), np.eye(3))], 1) + '"', t)
    open(f"assets/hooded-herbalist/rounds/r05/patches/{f}.txt", "w").write(t)
PY
# r05: m6 hair parting (skin peak + black strand), m7 knot ball (symmetric, top light / bottom shadow), m8 V-neck (symmetric)
$T --expr "lum > 150" --box 224,124,246,137 --seed 234,132 --fit 0.6 --fill "#fac591" > $P/p_partS.txt
$T --expr "lum < 22" --box 204,115,246,138 --seed 220,119 --fit 0.6 --fill "#0e0a08" > $P/p_partK.txt
$T --expr "lum >= 40" --box 232,508,258,537 --seed 245,520 --levels 78,92 --base --fit 0.6 --mirror auto > $P/p_ball.txt
$T --expr "lum > 150" --box 226,535,264,560 --seed 244,545 --fit 0.6 --mirror auto --fill auto > $P/p_vneck.txt
# m2/m9 pendant: dress around it (hides the old black spill), plate, left bevel, black frame + rune, all but the bevel symmetric
$T --expr "(lum >= 30) & (lum < 70)" --box 222,612,266,676 --seed 243,674 --fit 0.6 --fill "#49292d" > $P/p_pdress.txt
$T --expr "lum >= 60" --box 228,615,260,667 --seed 236,640 --seed 252,640 --fill-holes --fit 0.6 --mirror 244 --fill auto > $P/p_plate.txt
$T --expr "lum > 160" --box 228,615,244,667 --fit 0.5 --fit-sigma 0.5 --open 0 --min-area 2 --fill auto > $P/p_bevel.txt
$T --expr "lum < 30" --box 222,611,266,673 --seed 226,640 --fit 0.6 --mirror 244 --fill "#0e0a08" > $P/p_pframe.txt
for f in $P/*.txt; do echo "$(basename $f) $(wc -c <$f) $(grep -o 'fill="#[0-9a-f]*"' $f | tr '\n' ' ') $(grep -o 'mirror axis[^-]*' $f)"; done
$T --expr "lum < 55" --box 233,618,256,659 --seed 243,640 --open 0 --fit 0.5 --fit-sigma 0.5 --mirror 244 --fill "#17120f" > $P/p_rune.txt
