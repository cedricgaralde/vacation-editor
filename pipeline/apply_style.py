#!/usr/bin/env python3
"""Apply the Style's rules to a plan that already has its final timing (after the beat grid, before grading):

- speed ramps: the source span → eased 1×–4×–1× segments, natural sound muted
- J-cuts: at a section boundary, the next section's natural sound starts 0.5–1 s early
- L-cuts: after a speech cut followed by b-roll, the dialogue finishes over the b-roll (up to the end of
  the sentence, ≤ 3 s; otherwise a short room-tone tail)
- Chapter Cards on every section but the Montage; Lower Thirds only with a name from the Trip Notes
Features the Style doesn't have are removed. Picture cuts never move. Footage is only read.

usage: apply_style.py PLAN.json OUT.json [--review]
  --review: also prefix each cut's note with what will happen (for the review storyboard)
"""
import json, os, sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vlog_style

ROOT = Path(os.environ["VLOG_RUN"])
VISION = os.environ.get("VLOG_VISION", "claude")
style = vlog_style.load()
plan_p, out_p = Path(sys.argv[1]), Path(sys.argv[2])
review = "--review" in sys.argv
plan = json.loads(plan_p.read_text())
ana = {c["filename"]: c for c in json.loads((ROOT / "analysis" / f"clip_analysis_{VISION}.json").read_text())}
notes = os.environ.get("VLOG_NOTES_TEXT", "").lower()

J_LEAD, J_MIN = 0.75, 0.5          # s of the next section's sound before its picture
L_ROOM, L_MAX, L_MIN = 0.75, 3.0, 0.3


def speech_segs(f):
    a = ana.get(f) or {}
    return [(s["start"], s["end"]) for s in (a.get("audio") or {}).get("transcript", [])] if (a.get("audio") or {}).get("has_speech") else []


def audio_bad_zones(f):
    """hard-skip zones that are bad to *hear* (recording cues, flubbed takes); shaky picture is fine to hear"""
    a = ana.get(f) or {}
    return [z["range"] for z in a.get("preprocessing", {}).get("skip_zones", [])
            if z["action"] == "skip" and not z["type"].startswith("shaky")]


def is_speech(c):
    return c.get("audio") == "speech" and not c.get("mute")


log = {"ramps": 0, "j": 0, "l": 0, "cards": 0, "labels": 0}
cuts = []                                         # (section index, cut) in order
for si, sec in enumerate(plan["structure"]):
    for c in sec["clips"]:
        cuts.append((si, c))
        c.pop("audio_lead", None); c.pop("audio_trail", None)

# ---------- speed ramps ----------
for si, c in cuts:
    if c.get("transition") != "speed_ramp":
        continue
    if not style["speed_ramps"] or plan["structure"][si].get("montage"):
        c["transition"] = "cut"; c.pop("timeline", None); continue
    S = float(c["end"]) - float(c["start"])
    T = float(c.get("timeline") or vlog_style.ramp_target(S))
    S = min(S, vlog_style.ramp_source_max(T))
    if S / T < vlog_style.RAMP_MIN_GAIN:
        print(f"speed ramp dropped (too little movement): {c['file']} {c['start']}-{c['end']}")
        c["transition"] = "cut"; c.pop("timeline", None); c["end"] = float(c["start"]) + T
        continue
    c["end"] = float(c["start"]) + S
    c["timeline"] = T
    c["ramp"] = vlog_style.ramp_segments(S, T)
    c["mute"] = True                               # sped-up natural sound sounds wrong; music carries it
    log["ramps"] += 1

# ---------- on-screen text ----------
for sec in plan["structure"]:
    sec["chapter_card"] = bool(style["chapter_cards"] and not sec.get("montage"))
    log["cards"] += sec["chapter_card"]
    for c in sec["clips"]:
        lt = (c.get("lower_third") or "").strip()
        if not lt:
            c.pop("lower_third", None); continue
        if not style["lower_thirds"] or sec.get("montage"):
            c.pop("lower_third"); continue
        if lt.lower() not in notes:
            print(f"place label dropped (not in the trip notes): \"{lt}\"")
            c.pop("lower_third"); continue
        log["labels"] += 1

# ---------- J- and L-cuts ----------
if style["jl_cuts"]:
    for k in range(len(cuts) - 1):
        (si, a), (sj, b) = cuts[k], cuts[k + 1]
        if plan["structure"][sj].get("montage"):
            continue                                # never inside the Montage
        if is_speech(a) and not is_speech(b):       # L: let the line finish over the b-roll
            fa, end = a["file"], float(a["end"])
            cont = [se for ss, se in speech_segs(fa) if ss < end + 0.3 and se > end]
            trail = min(max(cont) + 0.2 - end, L_MAX) if cont else L_ROOM
            trail = min(trail, vlog_style.timeline_seconds(b) - 0.3, ana[fa]["duration"] - 0.05 - end)
            for z0, z1 in audio_bad_zones(fa):
                if end - 0.01 <= z0 < end + trail:
                    trail = z0 - end
            if trail >= L_MIN:
                a["audio_trail"] = round(trail, 3); log["l"] += 1
        elif sj != si and not is_speech(a) and not b.get("mute"):   # J: next section's sound leads in
            fb, start = b["file"], float(b["start"])
            lead = min(J_LEAD, start, vlog_style.timeline_seconds(a) - 0.3)
            for ss, se in speech_segs(fb) + [tuple(z) for z in audio_bad_zones(fb)]:
                if ss < start - 0.05 and se > start - lead:   # don't pull in the end of an earlier line / a cue
                    lead = min(lead, start - 0.05 - se)
            if lead >= J_MIN:
                b["audio_lead"] = round(lead, 3); log["j"] += 1

# ---------- review annotations ----------
if review:
    for k, (si, c) in enumerate(cuts):
        sec = plan["structure"][si]
        tags = [c.get("role", "")]
        if c.get("ramp"):
            tags.append(f"speed ramp {c['end'] - c['start']:.0f}s→{c['timeline']:.1f}s")
        if c.get("audio_lead"):
            tags.append(f"J-cut (sound {c['audio_lead']:.1f}s early)")
        if c.get("audio_trail"):
            tags.append(f"L-cut (line trails {c['audio_trail']:.1f}s)")
        text = []
        if sec.get("chapter_card") and c is sec["clips"][0]:
            text.append(f"CHAPTER CARD: {sec['section']}")
        if c.get("lower_third"):
            text.append(f"LABEL: {c['lower_third']}")
        pre = " · ".join(t for t in tags if t)
        c["note"] = (f"[{pre}] " if pre else "") + (" | ".join(text) + " — " if text else "") + c.get("note", "")

plan["style"] = style["name"]
out_p.write_text(json.dumps(plan, ensure_ascii=False, indent=2))
print(f"{out_p.name}: {style['name']} style — {log['cards']} chapter cards, {log['labels']} place labels, "
      f"{log['ramps']} speed ramps, {log['j']} J-cuts, {log['l']} L-cuts")
