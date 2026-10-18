# r02 plan

Round 1 rejected by owner: "all shit, significantly away from the original". Direction: bootstrap with an open-source tracer, then refine toward the original.

- a1: vtracer bootstrap, preset `detail`.
- a2: vtracer bootstrap, preset `balanced`.
- a3: vtracer bootstrap, preset `clean`.
- a4: vtracer bootstrap, preset `balanced`, quantized to 24 colors.
- a5: vtracer bootstrap, preset `clean`, quantized to 24 colors.
- a6: vtracer preset `fine`, quantized to 48 colors, optimized + recolored.
- a7: vtracer preset `lean`, quantized to 48 colors, optimized + recolored.
- a8: vtracer preset `detail`, optimized + recolored.
- a9: a7 + agent patch: right-side curl locks had merged into one black blob in every vtracer output; re-traced the lock fills from the source (trace.py, box 360,240-485,470) as a top layer.
- a10: a6 + the same right-hair patch.
