# r03 plan

Owner picked r02/a11 with flaws: "the belt outline on the bottom-left corner, the lack of some shadow details on the hood, the inner detail on the amulet, and the belt leaf with some innacurate orange chuncks".
Feedback is concrete, so N=1 per fix, combined, plus a variant only where a fix can be read two ways.

- Belt outline: a11's belt lines taper to hairlines on the left (outline-mask diff vs source). Re-trace lum<25 over the belt in spline mode.
- Hood shadows: quantizing merged the purple shade steps (source has inner-rim and cape-fold shadows at lum 40-50; a11 is one flat purple). `trace.py --levels 40,46,50` on the purple mask, inserted right after the hood/cape base fills so hair and outlines still sit on top.
- Amulet: neck ring hole was off-centre with a brown sliver; pendant was rounded with a blobbed rune. Redrawn as geometry measured from the source (ring ellipses; hexagonal pendant, bevel, rune strokes).
- Leaf: recolor picked rope orange for some leaflets. Re-traced veins (lum<32) and leaflets (olive, 2 levels) from the source.

- a1: a11 + all four fixes.
- a2: a1 with belt lines re-traced at lum<20 (lum<25 thickened lines where a11's own outline sat 1 px off) and the leaf traced from all olive pixels (a1 left a11's orange showing between leaflets), but its veins blurred out.
- a3: a2 with spline patches baked to integer relative coords (shade layer 28 KB -> 12 KB); leaf = olive base + 1 px polygon veins (`--open 0`) + outline.
- a4: a3 with spline veins (polygon veins let a speck of a11 orange through) and the leaf outline box pulled off the dress outline (it cut it straight at x=402).
