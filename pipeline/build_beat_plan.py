#!/usr/bin/env python3
"""Re-time an edit plan onto a music beat grid (style: fast beat-cut cold open + ~3 s body cuts,
every cut boundary on a beat). Footage is only read.

usage: build_beat_plan.py BASE_fixed.json OUT.json [--beat SECONDS] [--montage 20]
  --beat: one music beat (60/BPM); montage shots last 2 beats, body cuts whole beats
"""
import os
import json, math, re, sys
from fractions import Fraction
from pathlib import Path

ROOT = Path(os.environ["VLOG_RUN"])          # run folder: analysis/, plans, output/
FPS = Fraction(24000, 1001)
args = sys.argv[1:]
base_p, out_p = Path(args[0]), Path(args[1])
BEAT = float(args[args.index("--beat") + 1]) if "--beat" in args else 0.5
N_MONTAGE = int(args[args.index("--montage") + 1]) if "--montage" in args else None   # default: by length

base = json.loads(base_p.read_text())
if N_MONTAGE is None:   # ~20 one-second shots for a 4–5 min video, fewer for a short one
    _total = sum(float(c["end"]) - float(c["start"]) for s in base["structure"] for c in s["clips"])
    N_MONTAGE = int(min(20, max(8, round(_total / 14))))
# shot lengths in seconds -> whole beats for this tempo
MB = max(1, round(1.0 / BEAT))           # montage shot ≈ 1 s
NMIN = max(1, math.ceil(2.0 / BEAT - 0.01))
NMAX = max(NMIN, round(4.0 / BEAT))
NHOLD = max(NMAX, round(5.0 / BEAT))
VISION = os.environ.get("VLOG_VISION", "claude")
ana = {c["filename"]: c for c in json.loads((ROOT / f"analysis/clip_analysis_{VISION}.json").read_text())}

def clip_day(f):
    """camera-local date from a DJI-style name (YYYYMMDDhhmmss), else the file's creation date"""
    m = re.search(r"(20\d{6})_?\d{6}", f)
    return m.group(1) if m else (ana[f].get("creation_time") or "")[:10]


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


# ---------- montage: keep the editor's shots, add the best highlights from elsewhere ----------
mont_sec = base["structure"][0]
assert mont_sec.get("montage")
used = [(c["file"], (float(c["start"]) + float(c["end"])) / 2) for c in mont_sec["clips"]]   # montage moments
cands = []
for f, a in ana.items():
    if a["preprocessing"]["exclude"]:
        continue
    raw = ROOT / "analysis/raw" / f.rsplit(".", 1)[0] / ("vision_claude.json" if VISION == "claude" else "vision.json")
    if not raw.exists():
        continue
    for fr in json.loads(raw.read_text())["frames"]:
        if fr.get("quality", 0) >= 3 and fr.get("highlight", 0) >= 3:
            cands.append((fr["highlight"] + fr["quality"] / 10, f, fr["time"], fr.get("category", ""), fr["description"]))
cands.sort(reverse=True)
want = N_MONTAGE - len(mont_sec["clips"])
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
mont = [dict(c) for c in mont_sec["clips"]]
for c in mont:  # editor's montage shots → 2 beats, centred on their moment
    D = MB * BEAT
    c["start"] = place(c, D, False)
    c["end"] = c["start"] + D
# interleave: editor's shot, new shot, ...
mixed = []
for i in range(max(len(mont), len(extra))):
    if i < len(mont): mixed.append(mont[i])
    if i < len(extra): mixed.append(extra[i])
for c in mixed:
    c.pop("_cat", None); c["montage"] = True; c["audio"] = "montage"
    c.pop("fade_in", None)

# ---------- body: snap every cut to whole beats ----------
out_secs = [{"section": "Highlights — cold open", "montage": True, "title_card": False, "clips": mixed}]
for sec in base["structure"][1:]:
    nc = []
    for c in sec["clips"]:
        c = dict(c)
        d = float(c["end"]) - float(c["start"])
        speech = c.get("audio", "ambient") == "speech"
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
    out_secs.append({**{k: v for k, v in sec.items() if k != "clips"}, "title_card": False, "clips": nc})

# end on a bar line (4 beats) — stretch the last hold
allc = [c for s in out_secs for c in s["clips"]]
beats = sum(round((c["end"] - c["start"]) / BEAT) for c in allc)
last = allc[-1]
pad = (-beats) % 4
if pad and ok_range(last["file"], last["start"], last["end"] + pad * BEAT):
    last["end"] += pad * BEAT
elif pad:
    last["start"] -= pad * BEAT
allc[0]["fade_in"] = 0.5
last["fade_out"] = 2.0

# ---------- frame-exact boundaries on the beat grid (no accumulated rounding) ----------
T = 0
for c in allc:
    n = round((c["end"] - c["start"]) / BEAT)
    f0, f1 = round(T * BEAT * FPS), round((T + n) * BEAT * FPS)
    c["start"] = round(c["start"], 4)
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
print(f"montage {len(mixed)} × {2*BEAT:.1f}s; body avg {sum(body)/len(body):.2f}s, median {srt[len(srt)//2]:.1f}s, "
      f"<2.5s {sum(d<2.5 for d in body)}, 2.5-4s {sum(2.5<=d<=4 for d in body)}, >4s {sum(d>4 for d in body)}")
print("added to montage:", [(c["file"][4:12], c["note"][:40]) for c in extra])
