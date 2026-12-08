#!/usr/bin/env python3
"""Re-time an edit plan onto a music beat grid (style: fast beat-cut cold open + ~3 s body cuts,
every cut boundary on a beat). Footage is only read.

usage: build_beat_plan.py BASE_fixed.json OUT.json [--beat SECONDS]
  --beat: one music beat (60/BPM); Montage cuts last the whole number of beats nearest the Style's montage
          cut length, body cuts whole beats within the Style's pacing

Only timing changes: which cuts, their order and the section names come from the edit plan. The one exception is
the Montage, which is kept to the Style's size (classic 7–10, cinematic 5–8): topped up with the trip's best
moments when the planner picked too few, trimmed (lowest highlight score first) when it picked too many.
"""
import os
import json, math, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vlog_style
import clips as clipnames
from fractions import Fraction
from pathlib import Path

ROOT = Path(os.environ["VLOG_RUN"])          # run folder: analysis/, plans, output/
FPS = Fraction(24000, 1001)
args = sys.argv[1:]
base_p, out_p = Path(args[0]), Path(args[1])
BEAT = float(args[args.index("--beat") + 1]) if "--beat" in args else 0.5
STYLE = vlog_style.load()
MONTAGE_MIN, MONTAGE_MAX = STYLE["montage"]["min"], STYLE["montage"]["max"]

base = json.loads(base_p.read_text())
# shot lengths in seconds -> whole beats for this tempo
BODY = STYLE["body"]
MB = max(1, round(STYLE["montage"]["cut_seconds"] / BEAT))
NMIN = max(1, math.ceil(BODY["min_cut"] / BEAT - 0.01))
NMAX = max(NMIN, round(BODY["max_cut"] / BEAT))
NHOLD = max(NMAX, round(BODY["hold"] / BEAT))
VISION = os.environ.get("VLOG_VISION", "claude")
ana = {c["filename"]: c for c in json.loads((ROOT / f"analysis/clip_analysis_{VISION}.json").read_text())}

def clip_day(f):
    """camera-local date from a DJI-style name (YYYYMMDDhhmmss), else the file's creation date"""
    m = clipnames.when(f)
    return m[0] if m else (ana[f].get("creation_time") or "")[:10]


def limits(f):
    """usable [lo, hi] for a clip and its hard-skip zones"""
    a = ana[f]
    return 0.0, a["duration"] - 0.05, [z["range"] for z in a["preprocessing"]["skip_zones"] if z["action"] == "skip"]


def ok_range(f, s, e):
    lo, hi, hard = limits(f)
    return s >= lo and e <= hi and not any(min(e, z1) - max(s, z0) > 0.2 for z0, z1 in hard)


def steady(f, s, e):
    return any(w0 <= s and e <= w1 for w0, w1 in ana[f]["preprocessing"]["steady_windows"])


def place(c, D, speech):
    """choose [start, start+D] for a cut, staying close to the editor's choice"""
    f, s0, e0 = c["file"], float(c["start"]), float(c["end"])
    if speech:   # keep the (already speech-fixed) head, grow/shrink the tail
        cands = [s0, e0 - D, s0 - (D - (e0 - s0))]
    else:        # keep the middle of the chosen moment
        mid = (s0 + e0) / 2
        cands = [mid - D / 2, s0, e0 - D]
    cands += [s0 - k * 0.25 for k in range(1, 40)] + [s0 + k * 0.25 for k in range(1, 40)]
    for s in cands:
        if s >= 0 and ok_range(f, s, s + D) and (speech or steady(f, s, s + D)):
            return s
    for s in cands:
        if s >= 0 and ok_range(f, s, s + D):
            return s
    return None


def vision_frames(f):
    raw = ROOT / "analysis/raw" / clipnames.raw_name(f) / ("vision_claude.json" if VISION == "claude" else "vision.json")
    return json.loads(raw.read_text())["frames"] if raw.exists() else []


def moment_score(c):
    """highlight score of a cut: best analysed frame inside it, else the nearest frame"""
    frs = vision_frames(c["file"])
    if not frs:
        return 0
    s, e = float(c["start"]), float(c["end"])
    inside = [fr for fr in frs if s <= fr["time"] <= e]
    pick = inside or [min(frs, key=lambda fr: abs(fr["time"] - (s + e) / 2))]
    return max(fr.get("highlight", 0) + fr.get("quality", 0) / 10 for fr in pick)


# ---------- montage: the editor's shots, kept to 7–10 ----------
mont_sec = base["structure"][0]
assert mont_sec.get("montage"), "the first section of the edit plan must be the Montage"
if len(mont_sec["clips"]) > MONTAGE_MAX:
    ranked = sorted(range(len(mont_sec["clips"])), key=lambda i: moment_score(mont_sec["clips"][i]), reverse=True)
    keep = sorted(ranked[:MONTAGE_MAX])
    for i in sorted(ranked[MONTAGE_MAX:]):
        c = mont_sec["clips"][i]
        print(f"montage: dropped {c['file']} {float(c['start']):.1f}-{float(c['end']):.1f} "
              f"(highlight {moment_score(c):.1f})")
    mont_sec = {**mont_sec, "clips": [mont_sec["clips"][i] for i in keep]}
used = [(c["file"], (float(c["start"]) + float(c["end"])) / 2) for c in mont_sec["clips"]]   # montage moments
cands = []
for f, a in ana.items():
    if a["preprocessing"]["exclude"] or a.get("orientation") == "portrait":   # no vertical clips in the montage
        continue
    for fr in vision_frames(f):
        if fr.get("quality", 0) >= 3 and fr.get("highlight", 0) >= 3:
            cands.append((fr["highlight"] + fr["quality"] / 10, f, fr["time"], fr.get("category", ""), fr["description"]))
cands.sort(reverse=True)
want = max(0, MONTAGE_MIN - len(mont_sec["clips"]))   # top up only a short Montage
extra, seen_day = [], {}
# pass 1: the best moments (4+/4+) from clips not yet in the montage, ≤ 2 per day;
# pass 2 (little footage): other moments ≥ 4 s from any montage moment, any score ≥ 3
for strict in (True, False):
    for score, f, t, cat, desc in cands:
        if len(extra) >= want:
            break
        day = clip_day(f)
        if strict and (score < 4.4 or any(f == uf for uf, _ in used) or seen_day.get(day, 0) >= 2):
            continue
        if any(f == uf and abs(t - um) < 4 for uf, um in used):
            continue
        D = MB * BEAT
        s = next((x for x in [t - D / 2, t - D, t] if x >= 0 and ok_range(f, x, x + D) and steady(f, x, x + D)), None)
        if s is None:
            continue
        extra.append({"file": f, "start": s, "end": s + D, "audio": "montage", "note": desc, "_cat": cat})
        used.append((f, t)); seen_day[day] = seen_day.get(day, 0) + 1
for c in extra:
    print(f"montage: added {c['file']} {c['start']:.1f}-{c['end']:.1f} (planner picked fewer than {MONTAGE_MIN})")
mont = [dict(c) for c in mont_sec["clips"]]
for c in mont:  # editor's montage shots → beats nearest 1 s, centred on their moment
    D = MB * BEAT
    c["start"] = place(c, D, False)
    c["end"] = c["start"] + D
# the editor's order, top-up shots (if any) after them
mixed = mont + extra
for c in mixed:
    c.pop("_cat", None); c["montage"] = True; c["audio"] = "montage"
    c.pop("fade_in", None)

# ---------- body: snap every cut to whole beats ----------
out_secs = [{**{k: v for k, v in mont_sec.items() if k != "clips"}, "clips": mixed}]
for sec in base["structure"][1:]:
    nc = []
    for c in sec["clips"]:
        c = dict(c)
        d = float(c["end"]) - float(c["start"])
        speech = c.get("audio", "ambient") == "speech"
        if c.get("transition") == "speed_ramp":
            if STYLE["speed_ramps"] and not speech:      # the source span stays; only its on-screen length is set
                n = max(NMIN, min(NMAX, round(vlog_style.ramp_target(d) / BEAT)))
                c["end"] = c["start"] + min(d, vlog_style.ramp_source_max(n * BEAT))
                ok = ok_range(c["file"], c["start"], c["end"])
                if ok and (c["end"] - c["start"]) / (n * BEAT) >= vlog_style.RAMP_MIN_GAIN:
                    c["beats"] = n
                    nc.append(c)
                    continue
                print(f"speed ramp dropped ({'skip zone' if not ok else 'too little movement'}): "
                      f"{c['file']} {c['start']}-{c['end']}")
            c["transition"] = "cut"
        if speech:
            n = max(NMIN, math.ceil((d - 0.06) / BEAT))        # never shorter than the dialogue
        else:
            n = round(d / BEAT)                                 # nearest beat count
            n = max(NMIN, min(n, NHOLD if d >= 6 else NMAX))    # ~2–4 s, long holds up to ~5 s
        s = place(c, n * BEAT, speech)
        while s is None and n > NMIN:
            n -= 1; s = place(c, n * BEAT, speech)
        if s is None:
            sys.exit(f"cannot place {c['file']} {c['start']}-{c['end']}")
        c["start"], c["end"] = s, s + n * BEAT
        nc.append(c)
    out_secs.append({**{k: v for k, v in sec.items() if k != "clips"}, "clips": nc})

# end on a bar line (4 beats): stretch the last hold, or start it earlier, or shorten it — never into a skip zone
allc = [c for s in out_secs for c in s["clips"]]
def n_beats(c):
    return c["beats"] if c.get("transition") == "speed_ramp" else round((c["end"] - c["start"]) / BEAT)


beats = sum(n_beats(c) for c in allc)
last = allc[-1]
pad = (-beats) % 4
if pad and last.get("transition") == "speed_ramp":
    last["beats"] += pad
elif pad:
    lf, ls, le = last["file"], last["start"], last["end"]
    n_last = round((le - ls) / BEAT)
    if ok_range(lf, ls, le + pad * BEAT):
        last["end"] = le + pad * BEAT
    elif ls - pad * BEAT >= 0 and ok_range(lf, ls - pad * BEAT, le):
        last["start"] = ls - pad * BEAT
    elif last.get("audio") != "speech" and n_last - (4 - pad) >= NMIN:
        last["end"] = le - (4 - pad) * BEAT
    else:
        print(f"warning: could not end on a bar line ({pad} beat(s) short) without using a skip zone")
allc[0]["fade_in"] = 0.5
last["fade_out"] = 2.0

# ---------- frame-exact boundaries on the beat grid (no accumulated rounding) ----------
T = 0
for c in allc:
    n = n_beats(c)
    f0, f1 = round(T * BEAT * FPS), round((T + n) * BEAT * FPS)
    c["start"] = round(c["start"], 4)
    if c.get("transition") == "speed_ramp":
        c["timeline"] = float(Fraction(f1 - f0) / FPS)     # on screen; start..end is the source it covers
    else:
        c["end"] = c["start"] + float(Fraction(f1 - f0) / FPS)
    c["beats"] = n
    T += n

plan = {"title": base.get("title", "") + " (beat cut)", "beat_locked": True, "beat": BEAT,
        "structure": out_secs}
out_p.write_text(json.dumps(plan, ensure_ascii=False, indent=2))

durs = [c["beats"] * BEAT for c in allc]
body = [c["beats"] * BEAT for s in out_secs[1:] for c in s["clips"]]
srt = sorted(body)
print(f"{out_p}: {len(allc)} cuts, {T} beats = {T*BEAT//60:.0f}:{T*BEAT%60:04.1f}")
print(f"montage {len(mixed)} × {MB*BEAT:.1f}s; body avg {sum(body)/len(body):.2f}s, median {srt[len(srt)//2]:.1f}s, "
      f"<2.5s {sum(d<2.5 for d in body)}, 2.5-4s {sum(2.5<=d<=4 for d in body)}, >4s {sum(d>4 for d in body)}")
print("added to montage:", [(clip_day(c["file"]), c["note"][:40]) for c in extra])
