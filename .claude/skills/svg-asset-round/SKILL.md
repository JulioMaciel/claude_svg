---
name: svg-asset-round
description: Use when the user gives a raster image to vectorize, picks an SVG attempt, asks for refinements, or wants insights promoted into the global art/technical rules.
---

# SVG asset round

Paths are relative to the repo root. Tool: `python3 tools/svgtool.py`.

## New raster
1. Pick a kebab-case slug from what the image shows. Run `python3 tools/svgtool.py init <slug> <raster> --notes "<user's context>"`. If the source sits on a solid background (common for generated art), add `--key-bg 4` to make the border-connected background transparent; the original is kept as `source-original.png`.
2. Read `rules/art.md`, `rules/technical.md`, `rules/insights-pending.md`, and `assets/<slug>/source.png`.
3. Run THE algorithm: `python3 tools/pipeline.py <slug> --round 1` (draft -> source-guarded simplify -> seams; no per-image settings, ever). It writes the next attempt, logs it in plan.md and scores the round. Variants of the algorithm under test (a changed stage) may be added as further attempts of the same round, each made by the pipeline.
4. Read `sheet.png` (source | render | diff heatmap; black = match) and each `aK.audit.png` (the PostToolUse hook / pipeline eval writes scores; `python3 tools/audit.py <slug> <aK.svg> --out aK.audit.png` lists extra/lost/asym/box defects; the gap list is noisy, treat it as candidates). Check geometry at **viewer zoom**: the owner inspects live vectors zoomed in, so look at regions with `python3 tools/zoom.py <slug> x0,y0,x1,y1 <out.png> <svgs...>`, never 1x upscaled. Then run the `defect-scout` subagent on each attempt (Sonnet, text only) and the `svg-critic` on the round; every defect TYPE the scout names that the algorithm still makes goes to Algorithm work, never to a hand fix. Never present an attempt you have not seen rendered.
5. Commit the round (see CLAUDE.md). Build the live viewer with `python3 tools/viewer.py <slug> <round> aK aJ` and publish it with the Artifact tool with `capabilities: {db: {}, user: {}}` (Mark mode), updating the asset's viewer (`asset.json` "viewer"). Reply with the viewer link, one line per attempt (score + what differs visually), and your pick with a reason.

## Algorithm work (every mark ends here)
- The algorithm is `tools/pipeline.py` and the tools it calls (`bootstrap.py`, `simplify.py`, `trace.py` functions). A mark is a sample of a defect TYPE: find which stage makes it, change that stage so it fixes the type on any image, and add a detector to `tools/audit.py` when the type can be measured.
- Before keeping a change, run the `regression-checker` subagent (it runs `python3 tools/bench.py` over `bench/set.txt` against `bench/baseline.json` and looks at the audit sheets). Keep the change only on `verdict: keep`; then `python3 tools/bench.py --update` and commit the tool change, the new baseline and the reason together.
- Every finished asset joins `bench/set.txt`, so later changes are checked against it.
- The PreToolUse guard denies hand-built round attempts (`trace.py`/`compose.py`, simplify `--box/--drop/--cut`, round build scripts writing into `assets/*/rounds/`); scratch experiments are fine.
- Past hand techniques, now candidates to automate as stages: re-traced shading bands (`trace.py --levels`), one fitted shape per feature (`trace.py --fit`), exact symmetry (`--mirror auto`, driven by audit asym), ornament redraws.

## User picks
`python3 tools/svgtool.py pick <slug> <round> <aK> --why "<user's reason>"`. If the reason is a reusable preference, append it to `rules/insights-pending.md` with slug, round and the user's words. Commit.

## User asks for refinements
**Owner rule (2026-10-18):** marks test the pipeline, not this one image. Answer each mark with a general, automatic change (a simplify/trace pass, a detector in audit.py, a rule) that fixes that defect type on any image; never make per-image changes (hand-picked trace boxes/seeds/thresholds, local `--box` reduces, `--drop`/`--cut`): the focus is improving THE main algorithm.
1. `python3 tools/svgtool.py feedback <slug> <round> "<user's words>"`.
   Then read the owner's marks: ArtifactData `list` collection `marks` on the viewer URL with `out_dir` (scratchpad), then `python3 tools/marks.py <slug> <round> <out_dir>`; read every `rounds/rNN/marks/mK.png` crop (attempts there are rendered as zoomed vectors, like the viewer). After the fix, `marks.py <slug> <round> <out_dir> --check rMM/aK ...` writes before/after crops into the new round's `marks/`; read them before setting statuses. Each mark is a box on an attempt plus a note, which is the exact issue. When a later round fixes one, set its `status` (e.g. "fixed r04") with ArtifactData `update` so the viewer shows it green. Also `get` doc `prefs/rNN` (collection `prefs`, doc `rNN` e.g. `r3`): `hidden` lists attempts the owner collapsed in the viewer, a soft "not this one"; start refinements from the visible one.
2. For each mark: the defect type, the stage that makes it, the general change (see "Algorithm work"). Write that list in the next round's `plan.md`, with the bench result.
3. Next round `rNN+1` = `python3 tools/pipeline.py <slug> --round NN+1` once the changes are kept (more attempts only for algorithm variants still under test). Then `marks.py ... --check rNN+1/aK` and the `mark-checker` subagent on the crops; set statuses from its verdicts (only `fixed`), then New raster steps 4-5.

## Promoting insights
Move a pending insight into `rules/art.md` or `rules/technical.md` (Learned section, cited `(slug rNN)`) when the user confirms it or it appears on 2+ assets. When the critic's `score_disagreement` or the user's picks repeatedly contradict scores, record what the score misses as a pending insight.

## Growing the tooling
When a step repeats across assets and could be automated (a hook, command, subagent check, or tool flag), propose it to the user in one line; once they agree, build it and commit straight to `main`.

## Rules
- Never delete attempts or rounds; history.md and asset.json are append-only.
- Scores guide; the rendered view, the critic and the user decide.
