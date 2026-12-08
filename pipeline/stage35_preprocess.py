#!/usr/bin/env python3
"""Stage 3.5: merge meta/transcript/vision into analysis/clip_analysis.json (skill's standard
format) and annotate recommended ranges: shaky starts, dead air, repeats, recording cues.
Annotations only — the edit plan keeps the final say (skill principle)."""
import os
import json, statistics, sys
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(os.environ["VLOG_RUN"])          # run folder: analysis/, plans, output/
RAW = ROOT / "analysis" / "raw"
SRC = sys.argv[sys.argv.index("--vision") + 1] if "--vision" in sys.argv else "zai"
VISION_FILE = {"zai": "vision.json", "claude": "vision_claude.json"}[SRC]

# skill's cue list + Tagalog/English equivalents for this footage
CUES = ["开始了", "好了开始", "开始录了", "走了", "好了", "来了",
        "okay", "ok", "start", "recording", "game", "tara", "sige", "go", "ayan", "ready"]
SHAKY_ABS = 9.0           # mean abs diff (0-255) on 64x36 gray @4fps considered shaky
MAX_SILENT_RUN = 8.0      # "normal" mode: pure-visual cap 12-15s; we want 3-4s pacing so tighter


def fmt(t):
    return f"{int(t)//60}:{int(t)%60:02d}"


def shaky_start(motion, fps):
    """Seconds to skip at the head while the camera is still settling."""
    if len(motion) < fps * 2:
        return 0.0
    med = statistics.median(motion)
    thr = max(SHAKY_ABS, med * 2.0)
    k = 0
    # only consider the first 4 seconds
    while k < min(len(motion), fps * 4) and motion[k] > thr:
        k += 1
    return round(k / fps, 2) if k else 0.0


def shaky_end(motion, fps):
    med = statistics.median(motion) if motion else 0
    thr = max(SHAKY_ABS, med * 2.0)
    k = 0
    while k < min(len(motion), fps * 3) and motion[-1 - k] > thr:
        k += 1
    return round(k / fps, 2)


def steady_windows(motion, fps, dur, skip_head, skip_tail, min_len=2.0):
    """Contiguous ranges with motion below shaky threshold (usable b-roll)."""
    if not motion:
        return [[round(skip_head, 1), round(dur - skip_tail, 1)]]
    med = statistics.median(motion)
    thr = max(SHAKY_ABS, med * 2.0)
    wins, start = [], None
    for k, v in enumerate(motion + [999]):
        t = (k + 1) / fps
        ok = v <= thr and skip_head <= t <= dur - skip_tail
        if ok and start is None:
            start = t
        elif not ok and start is not None:
            if t - start >= min_len:
                wins.append([round(start, 1), round(t, 1)])
            start = None
    return wins


def detect_cues(segs, dur):
    z = []
    for s in segs:
        t = s["text"].strip().lower().strip(".!?,")
        short = len(t.split()) <= 3
        if short and s["start"] < 3.0 and any(t == c or t.startswith(c + " ") for c in CUES):
            z.append({"type": "recording_cue", "range": [s["start"], s["end"]], "text": s["text"], "action": "skip"})
        if short and s["end"] > dur - 3.0 and any(t == c for c in CUES):
            z.append({"type": "recording_cue", "range": [s["start"], s["end"]], "text": s["text"], "action": "skip"})
    return z


def detect_repeats(segs, thr=0.6):
    out = []
    for i, a in enumerate(segs):
        for b in segs[i + 1:]:
            if len(a["text"]) > 4 and SequenceMatcher(None, a["text"].lower(), b["text"].lower()).ratio() >= thr:
                # keep the later (usually the clean retake), skip the earlier
                out.append({"type": "repeat", "range": [a["start"], a["end"]], "text": a["text"],
                            "kept": b["text"], "action": "suggest_skip"})
                break
    return out


def dead_air(segs, rms, dur, head, tail):
    """Silent stretches (no speech) longer than MAX_SILENT_RUN inside the usable range."""
    marks = [head] + [x for s in segs for x in (s["start"], s["end"])] + [dur - tail]
    out = []
    # gaps between speech
    pts = [(head, None)] + [(s["start"], s["end"]) for s in segs] + [(dur - tail, None)]
    for (a0, a1), (b0, _) in zip(pts, pts[1:]):
        gap_start = a1 if a1 is not None else a0
        if b0 - gap_start > MAX_SILENT_RUN and segs:
            out.append({"type": "dead_air", "range": [round(gap_start + 1.0, 1), round(b0 - 0.5, 1)],
                        "action": "suggest_skip"})
    return out


def main():
    clips = []
    for d in sorted(RAW.iterdir()):
        mp = d / "meta.json"
        if not mp.exists():
            continue
        m = json.loads(mp.read_text())
        tr = json.loads((d / "transcript.json").read_text()) if (d / "transcript.json").exists() else {"segments": []}
        vi = json.loads((d / VISION_FILE).read_text()) if (d / VISION_FILE).exists() else {}
        dur = m["duration"]
        segs = tr.get("segments", [])
        fps = m.get("motion_fps", 4)
        motion = m.get("motion", [])

        head = shaky_start(motion, fps)
        tail = shaky_end(motion, fps)
        skip = []
        if head:
            skip.append({"type": "shaky_start", "range": [0.0, head], "action": "skip"})
        if tail:
            skip.append({"type": "shaky_end", "range": [round(dur - tail, 2), dur], "action": "skip"})
        skip += detect_cues(segs, dur)
        skip += detect_repeats(segs)
        skip += dead_air(segs, m.get("rms_per_sec", []), dur, head, tail)

        rs, re_ = head, dur - tail
        for z in skip:
            if z["type"] == "recording_cue" and z["range"][0] < 3.0:
                rs = max(rs, z["range"][1])
        if segs:
            if segs[0]["start"] - rs > 2.0:
                rs = max(rs, segs[0]["start"] - 0.5)
            if re_ - segs[-1]["end"] > 3.0:
                re_ = min(re_, segs[-1]["end"] + 1.5)
        elif dur > 5.0:
            rs = max(rs, 1.0)

        frames = vi.get("frames", [])
        reasons = []
        if dur < 1.5:
            reasons.append("too short")
        if m["orientation"] == "portrait" and os.environ.get("VLOG_SKIP_VERTICAL") == "1":
            reasons.append("vertical (--skip-vertical)")
        if frames and max(f.get("quality", 3) for f in frames) <= 1:
            reasons.append("vision: unusable quality")

        clips.append({
            "vision_source": SRC if vi else None,
            "filename": m["filename"],
            "duration": dur,
            "resolution": m["resolution"],
            "orientation": m["orientation"],
            "creation_time": m.get("creation_time"),
            "visual": [{"time": fmt(f.get("time", 0)), "t": f.get("time", 0),
                        "description": f.get("description", ""), "shot_type": f.get("shot_type", ""),
                        "camera": f.get("camera", ""), "mood": f.get("mood", ""),
                        "category": f.get("category", ""), "quality": f.get("quality"),
                        "highlight": f.get("highlight")} for f in frames],
            "summary": vi.get("summary", ""),
            "location_guess": vi.get("location_guess", ""),
            "audio": {
                "has_speech": bool(segs),
                "language": tr.get("language"),
                "mean_volume_db": m.get("mean_volume_db"),
                "max_volume_db": m.get("max_volume_db"),
                "transcript": segs,
            },
            "preprocessing": {
                "mode": "normal",
                "original_range": [0.0, dur],
                "recommended_range": [round(rs, 1), round(max(rs, re_), 1)],
                "skip_zones": skip,
                "steady_windows": steady_windows(motion, fps, dur, head, tail),
                "effective_speech": [segs[0]["start"], segs[-1]["end"]] if segs else None,
                "exclude": reasons,
            },
        })
    out = ROOT / "analysis" / f"clip_analysis_{SRC}.json"
    out.write_text(json.dumps(clips, ensure_ascii=False, indent=1))
    usable = [c for c in clips if not c["preprocessing"]["exclude"]]
    print(f"{len(clips)} clips -> {out}; usable={len(usable)}; "
          f"with speech={sum(c['audio']['has_speech'] for c in usable)}; "
          f"shaky starts trimmed={sum(any(z['type']=='shaky_start' for z in c['preprocessing']['skip_zones']) for c in clips)}")


if __name__ == "__main__":
    main()
