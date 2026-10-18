# r01 plan

Second test image, run through THE algorithm with no per-image settings.
- a1: the face came out black. Skia booleans (`pathops`) misread paths whose edges coincide (vtracer stacks shapes that share edges), so `--contain` grew a dark collar shape over the whole face.
- Fix (general, `simplify.py checked_op`): every contain/snap boolean is checked against the raster it should equal; on a mismatch it is retried with the input nudged by 1e-4 px, and skipped if no nudge agrees. hooded-herbalist is byte-identical. bearded-scholar goes from 88.2 to 92.8.
- a2: the fixed pipeline.

- a1: `python3 tools/pipeline.py bearded-scholar --round 1` (no per-image settings).
- a2: `python3 tools/pipeline.py bearded-scholar --round 1` (no per-image settings).
