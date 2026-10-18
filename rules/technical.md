# Global technical rules

Targets Godot 4.x import (ThorVG rasterizes SVG at import time). Promoted insights cite `(asset rNN)`.

## Structure
- Root `<svg>` with `viewBox` matching source aspect; no fixed px `width`/`height` other than those equal to the viewBox.
- Only vector shapes: `<path>`, `<rect>`, `<circle>`, `<ellipse>`, `<polygon>`, `<g>`, `<linearGradient>`/`<radialGradient>`. No `<image>`, no `<text>`, no external refs.
- No `<filter>`, `<mask>`, blend modes or CSS unless an asset explicitly needs them (weak ThorVG support, slow import).
- Group by part with `id`s (`body`, `head`, `weapon`, `shadow`...) so parts can be split or recolored later.
- Draw order back to front; shadow first.

## Size and precision
- Coordinates rounded to 1 decimal (0 for viewBox >= 512). Prefer relative path commands.
- Budget: aim < 8 KB per item/pawn part, < 24 KB per building. Fewer, larger shapes beat many slivers.
- Reuse colors via a small palette; fill only, strokes only for outlines.

## Transparency
- Background transparent unless the source has an opaque background that belongs to the asset.

## Learned (promoted from refinements)
<!-- - rule (asset rNN): reason -->
