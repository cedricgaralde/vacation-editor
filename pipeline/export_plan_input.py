#!/usr/bin/env python3
"""Render clip_analysis_<src>.json into the skill's compact text block for the planning LLM.
usage: export_plan_input.py zai|claude"""
import os
import json, re, sys
from pathlib import Path

ROOT = Path(os.environ["VLOG_RUN"])          # run folder: analysis/, plans, output/
src = sys.argv[1]
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import clips as clipnames


def clip_when(c):
    """date + clock for ordering: camera-local time from a DJI-style name, else the file's creation time"""
    m = clipnames.when(c["filename"])
    if m:
        d, h = m
    else:
        ct = (c.get("creation_time") or "").replace("-", "").replace(":", "")
        if len(ct) < 15:
            return "date unknown"
        d, h = ct[:8], ct[9:15]
    return f"{d[0:4]}-{d[4:6]}-{d[6:8]} (clock {h[0:2]}:{h[2:4]}, order only)"
clips = json.loads((ROOT / "analysis" / f"clip_analysis_{src}.json").read_text())
lines, n, tot = [], 0, 0.0
for c in clips:
    p = c["preprocessing"]
    if p["exclude"]:
        continue
    n += 1
    tot += c["duration"]
    when = clip_when(c)
    vert = " | VERTICAL (plays centred, blurred sides)" if c.get("orientation") == "portrait" else ""
    lines.append(f"━━━ {c['filename']} | {when} | {c['duration']:.1f}s | {c['resolution']}{vert} ━━━")
    if c.get("summary"):
        lines.append(f"  [summary] {c['summary']}  (location: {c.get('location_guess') or 'unknown'})")
    for v in c["visual"]:
        lines.append(f"  [frame {v['t']}s] {v['description']} | {v['shot_type']}/{v['camera']}/{v['mood']} "
                     f"| {v['category']} | quality {v.get('quality')} | highlight {v.get('highlight')}")
    if not c["visual"]:
        lines.append("  [frames] (no vision data)")
    a = c["audio"]
    lines.append(f"  [audio] mean {a['mean_volume_db']} dB, max {a['max_volume_db']} dB, "
                 f"speech={'yes' if a['has_speech'] else 'no'}")
    for s in a["transcript"]:
        lines.append(f"    {s['start']:.1f}-{s['end']:.1f}: {s['text']}")
    lines.append(f"  [trim] recommended range {p['recommended_range']}; steady windows {p['steady_windows']}")
    for z in p["skip_zones"]:
        lines.append(f"    ⊘ {z['range']} {z['type']} {('“'+z['text']+'”') if z.get('text') else ''} ({z['action']})")
    lines.append("")
hdr = f"# {n} usable landscape clips, {tot/60:.1f} min total. Portrait clips and clips <1.5s already removed.\n\n"
out = ROOT / "analysis" / f"plan_input_{src}.txt"
out.write_text(hdr + "\n".join(lines))
print(out, f"{len(hdr + chr(10).join(lines))//1024} KB, {n} clips")
