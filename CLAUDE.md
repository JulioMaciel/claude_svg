# claude_svg

Raster-to-SVG asset pipeline for a dark-fantasy medieval colony sim (RimWorld-like, Witcher / Elder Scrolls tone; Godot 4 imports the SVGs via ThorVG). The owner works through Claude chats; the tooling here (hooks, commands, subagents, skills, rules) grows from their feedback.

- Workflow: `.claude/skills/svg-asset-round/SKILL.md`. Commands: `/vectorize`, `/refine`, `/pick`, `/promote`.
- Global rules: `rules/art.md`, `rules/technical.md`. Candidate rules: `rules/insights-pending.md`.
- Tool: `python3 tools/svgtool.py init|eval|pick|feedback|status`. Deps in `requirements.txt` (SessionStart hook installs them in cloud sessions).
- Per asset: `assets/<slug>/{source.png, asset.json, history.md, final.svg, rounds/rNN/{plan.md, aK.svg, aK.png, sheet.png, scores.json}}`.

## Hard rules
- Always look at the rendered result (`sheet.png`) and compare it to the source before showing anything to the user.
- Write attempt SVGs with the Write tool so the PostToolUse hook auto-evaluates them.
- Never delete or overwrite attempts, rounds or history; everything is append-only.
- Owner prefers terse replies.

## Git
- Asset rounds, picks and rule promotions: commit to `main` and push, one commit per round (`<slug> r01: 3 attempts`).
- Tooling changes (`tools/`, `.claude/`): branch + PR for review.
