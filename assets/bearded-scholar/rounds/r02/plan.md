# r02 plan

Owner on r01: "why is it so blurry and noise compared to the first reference image? waaaaay inferior with thousands small deformed pieces". The source is small, soft and painterly (379x511, texture noise 0.29 vs the herbalist 0.15), and the pipeline traced its grain, flecks and blur rings faithfully. General answer, new pipeline stage 0 flatten: a Kuwahara filter at 2x, boxed back, radius from the measured noise (here 3; the herbalist gets 0 and is byte-identical). Also: a Skia crash in contain is now caught and retried. a1: 771 shapes (r01 a2: 1051), 126 KB (191), rims around the eyes and brows gone. Still fragmented: hair strands, beard edges, cloak flecks.

- a1: `python3 tools/pipeline.py bearded-scholar --round 2` (no per-image settings).
