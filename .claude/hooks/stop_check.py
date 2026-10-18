#!/usr/bin/env python3
"""Stop hook: owner rule -- everything is committed to main and pushed. Blocks ending a turn while repo changes are
uncommitted or commits are unpushed (once per stop; stop_hook_active lets the second attempt through)."""
import json, os, subprocess, sys

if json.load(sys.stdin).get("stop_hook_active"): sys.exit(0)
root = os.environ.get("CLAUDE_PROJECT_DIR", ".")
git = lambda *a: subprocess.run(["git", "-C", root, *a], capture_output=True, text=True).stdout.strip()
dirty = [l for l in git("status", "--porcelain").splitlines() if l]
ahead = git("rev-list", "--count", "@{u}..HEAD") if git("rev-parse", "--abbrev-ref", "@{u}") else ""
why = []
if dirty: why.append(f"{len(dirty)} uncommitted change(s), e.g. {dirty[0].split(maxsplit=1)[-1]}")
if ahead and ahead != "0": why.append(f"{ahead} unpushed commit(s)")
if why: print(json.dumps({"decision": "block", "reason": "Owner rule: commit to main and push before ending the turn (" + "; ".join(why) + ")."}))
