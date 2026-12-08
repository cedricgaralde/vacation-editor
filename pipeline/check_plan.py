#!/usr/bin/env python3
"""Validate an edit plan: files/ranges exist, skip zones avoided, pacing stats.
usage: check_plan.py PLAN.json zai|claude"""
import os
import json, sys
from pathlib import Path

ROOT = Path(os.environ["VLOG_RUN"])          # run folder: analysis/, plans, output/
plan = json.loads(Path(sys.argv[1]).read_text())
ana = {c["filename"]: c for c in json.loads((ROOT / "analysis" / f"clip_analysis_{sys.argv[2]}.json").read_text())}

errs, warns, cuts = [], [], []
for sec in plan["structure"]:
    for c in sec["clips"]:
        a = ana.get(c["file"])
        s, e = float(c["start"]), float(c["end"])
        cuts.append((sec["section"], e - s, bool(sec.get("montage"))))
        if not a:
            errs.append(f"unknown file {c['file']}"); continue
        if a["preprocessing"]["exclude"]:
            errs.append(f"{c['file']} is excluded: {a['preprocessing']['exclude']}")
        if not (0 <= s < e <= a["duration"] + 0.01):
            errs.append(f"{c['file']} bad range {s}-{e} (dur {a['duration']})")
        for z in a["preprocessing"]["skip_zones"]:
            zs, ze = z["range"]
            ov = min(e, ze) - max(s, zs)
            if ov > 0.3 and z["action"] == "skip":
                errs.append(f"{c['file']} {s}-{e} overlaps {z['type']} {z['range']}")
            elif ov > 0.3:
                warns.append(f"{c['file']} {s}-{e} overlaps suggested-skip {z['type']} {z['range']}")

durs = [d for _, d, _ in cuts]
body = [d for _, d, m in cuts if not m]
runs_long = max_run = run = 0
prev_long = None
for d in body:
    lng = d >= 5
    if lng:
        run = run + 1 if prev_long else 1
        runs_long = max(runs_long, run)
    prev_long = lng
srun = mrun = 0
for d in body:
    srun = srun + 1 if d < 2.6 else 0
    mrun = max(mrun, srun)

print(f"title: {plan.get('title')}")
print(f"sections: {len(plan['structure'])}, cuts: {len(cuts)}, total {int(sum(durs)//60)}:{sum(durs)%60:04.1f}")
print(f"avg cut {sum(durs)/len(durs):.2f}s (body {sum(body)/len(body):.2f}s), min {min(durs):.1f}, max {max(durs):.1f}")
print(f"max consecutive long(>=5s): {runs_long}, max consecutive short(<2.6s): {mrun}")
for s in plan["structure"]:
    print(f"  - {s['section']}: {len(s['clips'])} cuts, {sum(float(c['end'])-float(c['start']) for c in s['clips']):.1f}s")
print(f"errors: {len(errs)}")
for x in errs: print("  ✗", x)
print(f"warnings: {len(warns)}")
for x in warns[:15]: print("  !", x)
sys.exit(1 if errs else 0)
