---
name: svg-asset-round
description: Use when the user gives a raster image to vectorize, picks an SVG attempt, asks for refinements, or wants insights promoted into the global art/technical rules.
---

# SVG asset round

Paths are relative to the repo root. Tool: `python3 tools/svgtool.py`.

## New raster
1. Pick a kebab-case slug from what the image shows. Run `python3 tools/svgtool.py init <slug> <raster> --notes "<user's context>"`. If the source sits on a solid background (common for generated art), add `--key-bg 4` to make the border-connected background transparent; the original is kept as `source-original.png`.
2. Read `rules/art.md`, `rules/technical.md`, `rules/insights-pending.md`, and `assets/<slug>/source.png`.
3. Write `assets/<slug>/rounds/r01/plan.md`. **Bootstrap with the tracer first, never hand-draw from scratch** (owner rejected hand-built round 1 of hooded-herbalist as far from the source; tracer pipeline scored 95+ vs ~70): `python3 tools/bootstrap.py <slug> 1` (presets `fine`, `lean`; add `--preset detail --quantize 0` for an unquantized reference). It quantizes, traces with vtracer, then runs `tools/optimize.py` and `tools/recolor.py`.
4. Refine the best draft against its diff heatmap: find the worst blocks, crop source vs render, and fix what the tracer got wrong. Typical fix: regions where the tracer merged detail into one blob (e.g. hair locks) get a patch layer re-traced from the source with `python3 tools/trace.py <slug> --expr "lum < 16" --box x0,y0,x1,y1 --edge 12 --fill "#..."` and appended on top. Shading the quantizer flattened: `trace.py --levels T1,T2 --expr "<material mask>"` (nested shade bands from the source). Small geometric ornaments (rings, pendants, runes) the tracer blobs: redraw as geometry measured from the source pixels. Assemble with `python3 tools/compose.py <base.svg> <out.svg> --insert N:patch.txt --append patch.txt` (`--list` shows indices, `--drop N` removes a group being replaced; insert material shading right after that material's base fill so hair and outlines stay on top). Save each refinement as a new attempt.
   **Draw features, don't copy pixels** (owner, r03 marks): a feature that reads as one thing (eye, eyebrow, highlight stroke, leaf, seam line, wedge) becomes ONE fitted shape per colour: `trace.py --fit 0.6 --seed x,y --fill auto` (sub-pixel contour, corners pinned, CurveReduce; `--erode 2` for an outlined feature's inner fill, `--open 0 --fit-sigma 0.5` to keep thin tips), appended on top after `simplify.py --cut x,y,w,h[,maxlum]` drops the old fragments. Then `python3 tools/simplify.py <in> <out> --tol 1 --leak 12` over the whole image: folds specks, slivers and near-tone fragments into their neighbours (keeps shading bands) and CurveReduces every path (`--box` + higher `--tol` straightens one spot). Fix the defect TYPE across the image, not only the marked sample.
   Always pass `--src assets/<slug>/source.png` to simplify: it refuses folds that take a shape further from the source (keeps straps, highlights, shading bands; owner r04 marks m1/m3/m10). Mirror-symmetric source features (pendants, buckles, necklines, knots) are redrawn with `trace.py --fit ... --mirror auto` and appended AFTER the simplify, so reduce never breaks their symmetry. Last, `simplify.py <in> <out> --tol 0 --speck 0 --thin 0 --tone 0:0 --src <png> --snap 1.5` with `--contain --snap 1.5` so every shading piece stays inside the fill it shades and meets its outline (no spill, no sliver; owner r04 m4, r05 m3). Keep each round's trace and build commands as `patches.sh` / `build.sh` in the round folder.
5. Write `a1.svg..aN.svg` **with the Write tool**: the PostToolUse hook renders and scores the round after each write and returns the scores. (Bash-written files skip the hook; then run `eval` yourself.)
6. Read `sheet.png` (source | render | diff heatmap; black = match). Then check geometry at **viewer zoom**: the owner inspects live vectors zoomed in, where notches, wobbles and fragments invisible at 1x are obvious, so check regions with `python3 tools/zoom.py <slug> x0,y0,x1,y1 <out.png> <svgs...>` (vectors at zoom), never 1x upscaled. Then run `python3 tools/audit.py <slug> <aK.svg> --out <scratch>/audit.png` and read its sheet: extra/lost (colour the source has nowhere near, or source detail missing), asym (source symmetric, attempt not), box (straight cut edges); the gap list is noisy, treat it as candidates. Then run the `svg-critic` subagent on the round.
7. Fix clear misses as extra attempts in the same round (`a4.svg`...). Never present an attempt you have not seen rendered.
8. Commit the round (see CLAUDE.md for where it lands). Build the live viewer with `python3 tools/viewer.py <slug> <round> aK aJ` (best candidates) and publish it with the Artifact tool with `capabilities: {db: {}, user: {}}` (enables Mark mode), updating the asset's viewer (`asset.json` "viewer"; store the URL there on first publish). Reply with the sheet, the viewer link, one line per attempt (score + what differs visually), and your pick with a reason.

## User picks
`python3 tools/svgtool.py pick <slug> <round> <aK> --why "<user's reason>"`. If the reason is a reusable preference, append it to `rules/insights-pending.md` with slug, round and the user's words. Commit.

## User asks for refinements
**Owner rule (2026-10-18):** marks test the pipeline, not this one image. Answer each mark with a general, automatic change (a simplify/trace pass, a detector in audit.py, a rule) that fixes that defect type on any image; never make per-image changes (hand-picked trace boxes/seeds/thresholds, local `--box` reduces, `--drop`/`--cut`): the focus is improving THE main algorithm.
1. `python3 tools/svgtool.py feedback <slug> <round> "<user's words>"`.
   Then read the owner's marks: ArtifactData `list` collection `marks` on the viewer URL with `out_dir` (scratchpad), then `python3 tools/marks.py <slug> <round> <out_dir>`; read every `rounds/rNN/marks/mK.png` crop (attempts there are rendered as zoomed vectors, like the viewer). After the fix, `marks.py <slug> <round> <out_dir> --check rMM/aK ...` writes before/after crops into the new round's `marks/`; read them before setting statuses. Each mark is a box on an attempt plus a note, which is the exact issue. When a later round fixes one, set its `status` (e.g. "fixed r04") with ArtifactData `update` so the viewer shows it green. Also `get` doc `prefs/rNN` (collection `prefs`, doc `rNN` e.g. `r3`): `hidden` lists attempts the owner collapsed in the viewer, a soft "not this one"; start refinements from the visible one.
2. Next round `rNN+1`. Choose N by certainty: 1 if feedback is concrete and unambiguous, 2-3 if it can be read more than one way, 4-5 if all attempts were rejected and direction is unclear. State N and why in plan.md.
3. Start from the attempt the feedback refers to; repeat steps 4-8.

## Promoting insights
Move a pending insight into `rules/art.md` or `rules/technical.md` (Learned section, cited `(slug rNN)`) when the user confirms it or it appears on 2+ assets. When the critic's `score_disagreement` or the user's picks repeatedly contradict scores, record what the score misses as a pending insight.

## Growing the tooling
When a step repeats across assets and could be automated (a hook, command, subagent check, or tool flag), propose it to the user in one line; once they agree, build it and commit straight to `main`.

## Rules
- Never delete attempts or rounds; history.md and asset.json are append-only.
- Scores guide; the rendered view, the critic and the user decide.
