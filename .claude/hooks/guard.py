#!/usr/bin/env python3
"""PreToolUse(Bash) hook: owner rule (2026-10-18) -- no per-image changes, only THE algorithm (tools/pipeline.py).
Denies building round attempts by hand: per-image trace/compose runs, simplify with hand-placed --box/--drop/--cut,
or round build/patch scripts, when the command writes into assets/<slug>/rounds/. Scratch experiments stay allowed."""
import json, re, sys

cmd = (json.load(sys.stdin).get("tool_input") or {}).get("command", "")
hand = (re.search(r"tools/(trace|compose)\.py", cmd) or re.search(r"tools/simplify\.py[^|;&]*--(box|drop|cut)\b", cmd)
        or re.search(r"rounds/r\d+/(build|patches)\.sh", cmd))
if hand and re.search(r"assets/[^/\s]+/rounds/", cmd):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason":
        "Owner rule: no per-image changes. Round attempts come from `python3 tools/pipeline.py <slug> --round N`; "
        "fix a mark by changing the algorithm (pipeline stage / tool pass), then run tools/bench.py."}}))
