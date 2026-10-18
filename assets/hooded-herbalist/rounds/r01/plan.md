# r01 plan (N=3, first round)

Source: 497x859 chibi pawn on solid black, keyed to transparent (`--key-bg 4`).

- a1 palette-faithful: layered parts (body, hood, cape, hair, face, rope/pendant, belt/herbs) with sampled colors, 7-10 px dark outlines, curl highlight strokes, fold lines.
- a2 silhouette-simplified: same layout, fewer shapes (no folds, curls, blush, ears), flat single tone per material, heavier 12 px outer outline for game-scale read.
- a3 stylized-to-rules: a1 plus explicit light/shadow value steps from top-left, warm near-black outline, eye highlights, rune pendant as a faint teal magic accent.

## What actually happened (append-only)
- a1: faithful draft; neck skin was drawn under the hood, so it vanished. Superseded.
- a2: a1 with layer order fixed; holes under the collar knot, hair too black/flat. Superseded.
- a3/a4: re-measured face/ears/brows from source, hair fill #29201e, bigger curls; hair still read as a flat mass. Superseded.
- a5 (faithful, candidate): a4 + traced dark curl-line layer from source (`tools/trace.py`), wider hair, closed neck notch.
- a6 (simplified, candidate): flat tones, 12 px outline, single belt band, single herb leaf, ~3 KB.
- a7 (stylized, candidate): a5 + top-left light / right-side shadow per material, warm outline #1c1012, eye highlights, teal glowing rune.
- svg-critic on a5-a7: a5 > a7 > a6. Hair covered the hood flanks (head read as a black helmet at 64 px), ears drawn over hair, herb sprig fanned upward; a7 recolored the pendant and put eye highlights on the wrong side; a6 lost curls and props.
- a8 (faithful, candidate): a5 + hood widened / hair pulled inside the hood's inner edge (measured per row from source), ears behind the curl layer in darker skin, cape shadow under the hair line, sprig hanging leaves-down. Curl layer re-traced with relative coords (3.4 KB).
- a9 (stylized, candidate): a8 + warm outline on big shapes (curl lines stay near-black), right-side shadow wedges, top-left eye highlights, original stone with a flat teal rune (no gradient).
- a6 stays as the simplified candidate for comparison; critic recommends dropping it.
