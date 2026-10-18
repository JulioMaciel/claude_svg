# claude_svg

Raster-to-SVG asset pipeline for a dark-fantasy medieval colony sim (RimWorld-like, Witcher / Elder Scrolls tone; Godot 4 imports the SVGs via ThorVG). The owner works through Claude chats; the tooling here (hooks, commands, subagents, skills, rules) grows from their feedback.

- Workflow: `.claude/skills/svg-asset-round/SKILL.md`. Commands: `/vectorize`, `/refine`, `/pick`, `/promote`.
- Global rules: `rules/art.md`, `rules/technical.md`. Candidate rules: `rules/insights-pending.md`.
- **THE algorithm: `python3 tools/pipeline.py <slug> --round N`** (no per-image settings, owner rule); `python3 tools/bench.py` reruns it on `bench/set.txt` vs `bench/baseline.json`; subagents `defect-scout` (defect types left in an attempt, before finishing it), `regression-checker` (bench, before keeping any change) and `mark-checker` (before/after mark crops); hooks: auto eval + audit on attempt writes, a guard against hand-built rounds, a stop check for unpushed work.
- Tools: `python3 tools/svgtool.py init|eval|pick|feedback|status` (`init --key-bg` strips solid backgrounds); `tools/bootstrap.py` (vtracer → optimize → recolor) makes the first drafts; `tools/trace.py` re-traces masked source detail as patch layers (`--levels` for flattened shading); `trace.py --fit` draws one clean shape per feature instead; `tools/compose.py` inserts/appends/drops patches in a base SVG; `tools/simplify.py` (ported from svg-editor's CurveReduce + RASTER_TRACE merge) folds fragments and minimises anchors, `--src` refuses folds that drift from the source, `--contain`/`--snap` keep shading pieces inside their fill and joined to its edge, `--cut`/`--drop` remove replaced fragments; `trace.py --mirror auto` makes a symmetric feature exactly symmetric, `--smooth x,y` keeps a rounded end. `tools/audit.py` lists gap/extra/lost/asym/box defects over the whole image before a round is shown. `tools/viewer.py` builds a live side-by-side/overlay/in-game HTML viewer of a round for the Artifact tool, with a Mark mode where the owner boxes issues; `tools/marks.py` crops those marks (source vs attempt as zoomed vectors; `--check` for before/after); `tools/zoom.py` shows any region that way. Deps in `requirements.txt` (SessionStart hook installs them in cloud sessions).
- Per asset: `assets/<slug>/{source.png, asset.json, history.md, final.svg, rounds/rNN/{plan.md, aK.svg, aK.png, sheet.png, scores.json}}`.

## Hard rules
- Always look at the rendered result (`sheet.png`) and compare it to the source before showing anything to the user.
- Write attempt SVGs with the Write tool so the PostToolUse hook auto-evaluates them.
- Never delete or overwrite attempts, rounds or history; everything is append-only.
- Owner prefers terse replies.

## Git
- Commit everything (assets, rules, tooling) directly to `main` and push. No branches or PRs (owner's rule).
- One commit per round or change, e.g. `<slug> r01: 3 attempts`.
