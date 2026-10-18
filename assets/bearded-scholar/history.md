# bearded-scholar

Source: `/mnt/user-data/uploads/hearth/0827e481-63d5-4dca-b864-b35226a9ce7f/0827e481-63d5-4dca-b864-b35226a9ce7f.png` (379x511)
Second test image (owner, 2026-10-18): bearded man, dark wavy hair, navy cloak with gold trim and sun brooch, leather armour, belt, scroll. Exercises THE algorithm; no per-image changes.

## 2026-10-18T17:48:58Z
**Round 1 evaluated** (1 attempts, best by score: a1)

- a1: 88.2 (ssim 0.817, dE 5.06, edge 0.892, 189226B, 1051 paths)

## 2026-10-18T18:17:46Z
**Round 1 evaluated** (2 attempts, best by score: a2)

- a1: 88.2 (ssim 0.817, dE 5.06, edge 0.892, 189226B, 1051 paths) 
- a2: 92.8 (ssim 0.887, dE 2.01, edge 0.907, 191454B, 1051 paths)
# bearded-scholar history

## r01 (2026-10-18)
- Second test image (owner). a1 from the pipeline came out with a black face (pathops boolean failure); `checked_op` fix -> a2, 92.8.

## 2026-10-18T18:54:34Z
**Round 2 evaluated** (1 attempts, best by score: a1)

- a1: 92.6 (ssim 0.871, dE 2.2, edge 0.934, 125681B, 771 paths)

## r02 (2026-10-18)
- Owner: r01 far noisier than the herbalist. Pipeline gained a noise-adaptive Kuwahara flatten stage -> a1 (92.6, 771 shapes, 126 KB).
