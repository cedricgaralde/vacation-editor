#!/usr/bin/env python3
"""Keep an edit plan honest about the footage folder it was made from.

usage: plan_footage.py record PLAN.json   remember which clips the planner saw (PLAN.footage.json)
       plan_footage.py check PLAN.json    before rendering: stop if the plan uses a clip that is gone,
                                          warn (suggest --replan) if clips were added since planning
"""
import json, os, sys
from pathlib import Path

ROOT = Path(os.environ["VLOG_RUN"])
FOOTAGE = Path(os.environ["VLOG_FOOTAGE"])
mode, plan_p = sys.argv[1], Path(sys.argv[2])
seen_p = plan_p.with_suffix(".footage.json")
inv = [m["filename"] for m in json.loads((ROOT / "analysis" / "inventory.json").read_text()) if not m.get("broken")]

if mode == "record":
    seen_p.write_text(json.dumps(sorted(inv), indent=1))
    sys.exit(0)

plan = json.loads(plan_p.read_text())
used = sorted({c["file"] for s in plan["structure"] for c in s["clips"]})
missing = [f for f in used if not (FOOTAGE / f).exists()]
if missing:
    sys.exit(f"the edit plan uses {len(missing)} clip(s) that are no longer in {FOOTAGE}:\n  "
             + "\n  ".join(missing)
             + "\nput them back, or make a new plan with --replan")
if seen_p.exists():
    added = sorted(set(inv) - set(json.loads(seen_p.read_text())))
    if added:
        print(f"note: {len(added)} clip(s) were added after this edit plan was made, so it doesn't use them: "
              + ", ".join(added[:8]) + (" …" if len(added) > 8 else "")
              + "\n      run with --replan to make a plan that includes them")
