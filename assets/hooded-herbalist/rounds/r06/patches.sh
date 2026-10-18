#!/bin/bash
# r06 redraws (owner's r05 marks): neck V (m1, m2) mirrored, belt rope wraps (m7-m9), tassel tip (m10)
set -e
cd "$(dirname "$0")/../../../.."
T="python3 tools/trace.py hooded-herbalist"; P=assets/hooded-herbalist/rounds/r06/patches
G="(r - b > 12) & (r - b < 30)"; O="(r - b > 34) & (lum > 55)"
$T --expr "(lum >= 45) & (lum < 95) & $G" --box 222,548,268,592 --seed 230,570 --seed 258,570 --fit 0.6 --mirror 244.5 --fill auto > $P/n_shirt.txt
$T --expr "(lum >= 45) & (lum < 66) & $G" --box 238,560,251,592 --seed 244,575 --open 0 --fit 0.6 --fit-sigma 0.5 --mirror 244.5 --fill auto > $P/n_band.txt
$T --expr "$O" --box 213,578,277,604 --seed 219,586 --seed 268,586 --open 0 --fit 0.6 --fit-sigma 0.5 --mirror 244.5 --fill auto > $P/n_cords.txt
$T --expr "(lum >= 18) & (lum < 60) & (r - b > 12)" --box 232,590,257,600 --open 0 --min-area 2 --fit 0.5 --fit-sigma 0.5 --mirror 244.5 --fill "#452729" > $P/n_gaps.txt
$T --expr "$O" --box 330,685,375,745 --smooth 333,704 --smooth 348,702 --open 0 --fit 1.2 --fit-sigma 0.6 --levels 74 --base > $P/r_rope.txt
$T --expr "$O" --box 290,798,317,832 --open 0 --fit 1.2 --fit-sigma 0.6 --levels 74 --base > $P/t_tip.txt
# m13: r05 p_partS took the skin shade (lum ~172) under the peak and rounded it at the box edge; skin only
$T --expr "lum > 188" --box 224,124,246,137 --seed 234,132 --fit 0.6 --fill "#fac591" > $P/p_partS.txt
for f in $P/*.txt; do echo "$(basename $f) $(wc -c <$f) $(grep -o 'fill="#[0-9a-f]*"' $f | tr '\n' ' ')"; done
