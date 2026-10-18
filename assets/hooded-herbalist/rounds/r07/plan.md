# r07 plan

First round made by THE algorithm alone (`tools/pipeline.py`, no per-image settings). Answers r06 m1 (fold line: black part and brown continuation offset): `simplify.py --contain` now treats a source tie within a CIEDE2000 JND as a tie when the spill lies on the walls of the channel, so a tone of a stroke is clipped to that stroke and both pieces taper as one line. Bench: score 95.5 (+0.0), findings +0. Not fixed: r06 m5/m6 (junction lumps) need their own general stage.

- a1: `python3 tools/pipeline.py hooded-herbalist --round 7` (no per-image settings).
