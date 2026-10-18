#!/bin/bash
# rebuild r05 attempts (run from repo root)
set -e
DROPS="27 62 195 197 198 212.14 219 220 221 222 223 224 39 100 129 48 111 115 179 70 117 151 162 168"
S=${S:-/tmp/r05}; mkdir -p $S
R=assets/hooded-herbalist/rounds; P=$R/r05/patches; SRC=assets/hooded-herbalist/source.png
# 1. r04's a1 again, with the regenerated r04 redraws
python3 tools/compose.py $R/r03/a5.svg $S/b1.svg --drop 248 --drop 249 --insert 247:$P/lf_out.txt --insert 247:$P/lf_body.txt
python3 tools/simplify.py $S/b1.svg $S/b2.svg --tol 0 --speck 0 --thin 0 --tone 0:0 --cut 266,202,72,27,120 --cut 148,202,74,28,120 --cut 274,222,30,20 --cut 184,220,32,22 --cut 272,226,70,60,60 --cut 146,226,70,60,60 --cut 279,540,32,38 --cut 180,540,32,37
python3 tools/simplify.py $S/b2.svg $S/b2r.svg --speck 0 --thin 0 --tone 0:0 --tol 2 --box 318,640,24,32 --box 274,490,14,14
python3 tools/compose.py $S/b2r.svg $S/c1.svg $(for f in f_lidR f_lidL f_browR f_browRi f_browL f_browLi f_eyeR f_eyeRi f_eyeL f_eyeLi p_dress p_dshade p_dline p_wedgeR p_wedgeL; do echo --append $P/$f.txt; done)
# 2. drop what r05 redraws: hair-parting rectangles (m6), knot ball (m7), V-neck skin (m8), pendant (m2, m9)
python3 tools/simplify.py $S/c1.svg $S/c2.svg --tol 0 --speck 0 --thin 0 --tone 0:0 $(for d in $DROPS; do echo --drop $d; done)
# 3. simplify (a1: r04 a3's level, a2: r04 a2's level), source-guarded; then the r05 redraws on top, untouched
python3 tools/simplify.py $S/c2.svg $S/s1.svg --tol 1.5 --leak 12 --tone 8:120 --tone 2:900 --speck 16 --src $SRC --report > $S/s1.log
python3 tools/simplify.py $S/c2.svg $S/s2.svg --tol 1 --leak 12 --src $SRC --report > $S/s2.log
NEW="p_partS p_partK p_ball p_vneck p_pdress p_plate p_bevel p_rune p_pframe"
for k in 1 2; do
  python3 tools/compose.py $S/s$k.svg $S/t$k.svg $(for f in $NEW; do echo --append $P/$f.txt; done)
  # 4. m4: the shading piece meets the outline it sits against (exact shared curve), and its mirror twin
  python3 tools/simplify.py $S/t$k.svg $R/r05/a$k.svg --tol 0 --speck 0 --thin 0 --tone 0:0 --src $SRC --snap 1.5 --snap-tone 0 --snap-tol 0 --box 340,240,24,32 --box 125,240,24,32 --report > $S/snap$k.log
done
# 5. a3/a4: the seam snap over the whole image (only shades of a fill, never line art), not just the m4 box
for k in 1 2; do
  python3 tools/simplify.py $S/t$k.svg $R/r05/a$((k + 2)).svg --tol 0 --speck 0 --thin 0 --tone 0:0 --src $SRC --snap 1.5 --report > $S/wsnap$k.log
done
python3 tools/svgtool.py eval hooded-herbalist 5 >/dev/null
