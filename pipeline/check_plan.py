#!/usr/bin/env python3
"""Validate an edit plan: files/ranges exist, skip zones avoided, pacing stats.
usage: check_plan.py PLAN.json zai|claude"""
import os
import json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import vlog_style

ROOT = Path(os.environ["VLOG_RUN"])          # run folder: analysis/, plans, output/
plan = json.loads(Path(sys.argv[1]).read_text())
ana = {c["filename"]: c for c in json.loads((ROOT / "analysis" / f"clip_analysis_{sys.argv[2]}.json").read_text())}

errs, warns, cuts = [], [], []
for sec in plan["structure"]:
    for c in sec["clips"]:
        a = ana.get(c["file"])
        s, e = float(c["start"]), float(c["end"])
        shown = vlog_style.ramp_target(e - s) if c.get("transition") == "speed_ramp" else e - s
        cuts.append((sec["section"], shown, bool(sec.get("montage"))))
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

# ---------- style rules ----------
style = vlog_style.load()
notes = os.environ.get("VLOG_NOTES_TEXT", "").lower()
TIGHT = ("close-up", "extreme-close-up")


def shot_type(c):
    """shot type of the analysed keyframe nearest the middle of the cut"""
    fr = (ana.get(c["file"]) or {}).get("visual") or []
    if not fr:
        return ""
    m = (float(c["start"]) + float(c["end"])) / 2
    return min(fr, key=lambda f: abs(f["t"] - m)).get("shot_type", "")


mont = plan["structure"][0] if plan["structure"] and plan["structure"][0].get("montage") else None
if mont is None:
    errs.append("the first section must be the montage (\"montage\": true)")
elif not style["montage"]["min"] <= len(mont["clips"]) <= style["montage"]["max"]:
    warns.append(f"montage has {len(mont['clips'])} cuts; the {style['name']} style wants "
                 f"{style['montage']['min']}–{style['montage']['max']} (it will be topped up / trimmed)")
for sec in plan["structure"]:
    name, cl = sec["section"], sec["clips"]
    ramps = [c for c in cl if c.get("transition") == "speed_ramp"]
    labels = [c for c in cl if c.get("lower_third")]
    if sec.get("montage") and (ramps or labels):
        errs.append(f"montage: no speed ramps or place labels allowed")
    if ramps and not style["speed_ramps"]:
        warns.append(f"{name}: speed ramps are not part of the {style['name']} style (ignored)")
    if len(ramps) > 1:
        errs.append(f"{name}: {len(ramps)} speed ramps (at most one per section)")
    for c in ramps:
        span = float(c["end"]) - float(c["start"])
        if not 4.0 <= span <= 13.0:
            errs.append(f"{name}: speed ramp {c['file']} {c['start']}-{c['end']} covers {span:.1f} s of source "
                        "(needs 5–12 s of continuous movement)")
    if labels and not style["lower_thirds"]:
        warns.append(f"{name}: place labels are not part of the {style['name']} style (ignored)")
    if len(labels) > 1:
        errs.append(f"{name}: {len(labels)} place labels (at most one per section)")
    for c in labels:
        if c["lower_third"].strip().lower() not in notes:
            errs.append(f"{name}: place label \"{c['lower_third']}\" is not a name from the trip notes")
    vert = [c for c in cl if (ana.get(c["file"]) or {}).get("orientation") == "portrait"]
    if vert and sec.get("montage"):
        errs.append(f"montage: vertical clip {vert[0]['file']} (vertical clips never go in the montage)")
    elif cl and not sec.get("montage") and cl[0] in vert:
        errs.append(f"{name}: opens on vertical clip {cl[0]['file']} (open on a landscape shot)")
    if style["shot_order"] and not sec.get("montage") and cl and shot_type(cl[0]) in TIGHT:
        warns.append(f"{name}: opens on a {shot_type(cl[0])} (wide → medium → tight reads better)")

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
