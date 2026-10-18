#!/usr/bin/env python3
"""PostToolUse hook: when an attempt SVG (assets/<slug>/rounds/rNN/aK.svg) is written, render + score its round
and hand the scores back to Claude, so no attempt reaches the user unrendered."""
import json, os, re, subprocess, sys
from pathlib import Path

path = (json.load(sys.stdin).get("tool_input") or {}).get("file_path", "")
m = re.search(r"assets/([^/]+)/rounds/r(\d+)/a\d+\.svg$", path)
if not m:
    sys.exit(0)

root = Path(os.environ.get("CLAUDE_PROJECT_DIR", Path(__file__).resolve().parents[2]))
slug, rnd = m.group(1), int(m.group(2))
p = subprocess.run([sys.executable, str(root / "tools/svgtool.py"), "eval", slug, str(rnd)], capture_output=True, text=True)
if p.returncode:
    print(f"svgtool eval {slug} {rnd} failed:\n{p.stderr[-2000:]}", file=sys.stderr)
    sys.exit(2)

scores = json.loads((root / f"assets/{slug}/rounds/r{rnd:02d}/scores.json").read_text())
lines = [f"{k}: score {v['score']} ssim {v['ssim']} dE {v['deltaE']} edge {v['edge_f1']} "
         f"{v['lint']['bytes']}B {', '.join(v['lint']['issues'])}".rstrip() for k, v in scores.items()]
ctx = (f"Auto-eval {slug} r{rnd:02d}:\n" + "\n".join(lines) +
       f"\nRead assets/{slug}/rounds/r{rnd:02d}/sheet.png before presenting this round.")
print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": ctx}}))
