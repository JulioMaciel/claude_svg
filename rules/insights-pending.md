# Pending insights

Candidate rules from refinement rounds. Promote to art.md / technical.md when the user confirms or the same insight shows up on 2+ assets.

<!-- - [art|tech] rule — source: <slug> rNN, user quote: "..." -->
- [tech] Curly/wavy hair: hand-drawn scallops plus highlight strokes read as a flat mass; a traced dark curl-line layer over a hand-built base fill (#29201e-ish, not pure black) matched far better (+2 score, visibly). — source: hooded-herbalist r01 (agent observation, not yet user-confirmed)
- [tech] Generated sources often arrive on solid black; key the background (`init --key-bg 4`) before scoring or alpha IoU and outlines are meaningless. — source: hooded-herbalist r01 (agent observation)
- [art] Draw order matters for chibi pawns: hood → torso skin → cape → hair → face; skin drawn under the hood disappears. — source: hooded-herbalist r01 a1 (agent observation)
- [art] A framing garment (hood, cowl, coif, helmet) must stay the outer silhouette and show its own color as a visible band around hair/face at game scale; keep hair inside the garment's inner edge and spill out only where the source does. Scores did not catch this (a5 scored higher than the fixed a8). — source: hooded-herbalist r01, svg-critic
- [tech] Check every round at 64 px tall too; traced sub-pixel detail inflates SSIM without helping in-game readability. — source: hooded-herbalist r01, svg-critic
