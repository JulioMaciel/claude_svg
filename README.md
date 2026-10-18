# claude_svg

Raster in, N SVG attempts out, pick or refine, lessons flow into global rules. Driven from Claude chats.

## Loop
1. `/vectorize` with a raster: `svgtool init`, then `tools/bootstrap.py` traces drafts with vtracer (quantize → trace → optimize → recolor from source), and the agent refines them against the diff heatmap.
2. Each attempt write triggers a hook that renders (resvg), scores against the source and builds `sheet.png` (source | render | diff heatmap).
3. The `svg-critic` subagent reviews the round against the source and rules; misses get fixed before you see it.
4. Each round's viewer page (Artifact) lets you turn on **Mark an issue**, box a problem on any attempt and type what's wrong; the agent reads the marks (`tools/marks.py` crops source vs attempt) before refining.
5. `/pick <slug> rNN/aK [why]` sets `final.svg`, or `/refine <slug> <feedback>` starts the next round.
6. Reusable feedback lands in `rules/insights-pending.md`; `/promote` moves confirmed ones into `rules/art.md` / `rules/technical.md`.

## N per round
r01: 3. Refinement: 1 when feedback is concrete, 2-3 when ambiguous, 4-5 when everything was rejected.

## Score
0-100 = 0.35 SSIM + 0.25 color (CIEDE2000, capped at 40) + 0.2 alpha IoU + 0.2 edge F1 (2 px tolerance), on a gray matte. A guide, not the judge.

## Local use
`python3 -m pip install -r requirements.txt`, then `python3 tools/svgtool.py --help`.
