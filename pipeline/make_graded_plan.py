#!/usr/bin/env python3
"""Copy a plan, attaching per-cut grade params (measured over each cut) and a look.
usage: make_graded_plan.py PLAN.json OUT.json LOOK"""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import grade
src, out, look = sys.argv[1:4]
plan = json.loads(Path(src).read_text())
grade.write_luts()
plan["grade_look"] = look
n = warm = 0
for s in plan["structure"]:
    for c in s["clips"]:
        c["grade"] = grade.measure(grade.FOOTAGE / c["file"], c["start"], c["end"])
        c["look"] = look
        n += 1; warm += c["grade"]["warm_lit"] or c["grade"]["night"]
Path(out).write_text(json.dumps(plan, ensure_ascii=False, indent=2))
print(f"{out}: {n} cuts graded with '{look}', {warm} treated as warm-lit/night")
