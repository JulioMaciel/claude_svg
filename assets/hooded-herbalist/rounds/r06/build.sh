#!/bin/bash
# r06 from r05's pre-simplify file c2 (rounds/r05/build.sh steps 1-2); run from repo root
set -e
S=${S:-/tmp/r06}; S5=${S5:-/tmp/r05}; mkdir -p $S
R=assets/hooded-herbalist/rounds; P5=$R/r05/patches; P=$R/r06/patches; SRC=assets/hooded-herbalist/source.png
# 1. drop the old pieces the r06 redraws replace: neck V shirt + centre band (m1), cords + dress gaps (m2), belt rope (m7-m9), tassel tip (m10), and the dark hair blob (m14)
python3 tools/simplify.py $S5/c2.svg $S/c3.svg --tol 0 --speck 0 --thin 0 --tone 0:0 \
  --cut 220,546,50,46,100 --cut 211,576,68,30,120 --cut 331,686,44,60,120 --cut 291,799,26,33,120 --cut 321,404,11,11,40
# 2. simplify: a1 = r05 a4's level (tol 1), a2 = stronger reduce only (tol 1.5, merge tiers unchanged)
python3 tools/simplify.py $S/c3.svg $S/s1.svg --tol 1 --leak 12 --src $SRC > $S/s1.log
python3 tools/simplify.py $S/c3.svg $S/s2.svg --tol 1.5 --leak 12 --src $SRC > $S/s2.log
NEW="$P/p_partS $P5/p_partK $P5/p_ball $P5/p_vneck $P5/p_pdress $P5/p_plate $P5/p_bevel $P5/p_rune $P5/p_pframe $P/n_shirt $P/n_band $P/n_cords $P/n_gaps $P/r_rope $P/t_tip"
# 3. local CurveReduce at the 'simplify / straight line' marks (m4 m5 m6 m11 m12 m14) and their mirror spots
BOX="--box 279,587,11,9 --box 199,587,11,9 --box 337,593,16,20 --box 347,593,22,18 --box 120,593,22,18 --box 386,655,16,11 --box 87,655,16,11 \
  --box 103,725,8,9 --box 382,725,8,9 --box 315,401,17,16 --box 157,401,17,16"
for k in 1 2; do
  python3 tools/compose.py $S/s$k.svg $S/t$k.svg $(for f in $NEW; do echo --append $f.txt; done)
  python3 tools/simplify.py $S/t$k.svg $S/u$k.svg --tol 3 --speck 0 --thin 0 --tone 0:0 $BOX
  # 4. shading pieces kept inside their fill (m3) and joined to its outline (r04 m4), whole image
  python3 tools/simplify.py $S/u$k.svg $R/r06/a$k.svg --tol 0 --speck 0 --thin 0 --tone 0:0 --src $SRC --contain --snap 1.5 --report > $S/snap$k.log
done
python3 tools/svgtool.py eval hooded-herbalist 6 >/dev/null
