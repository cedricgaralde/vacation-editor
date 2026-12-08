"""The vlog's Style: a named editing recipe in pipeline/styles/<name>/ (style.json for the numbers and switches,
brief.md for the taste part the planner reads). The Style comes from env VLOG_STYLE (default: cinematic)."""
import json, os
from pathlib import Path

STYLES = Path(__file__).parent / "styles"
DEFAULT = "cinematic"


def names():
    return sorted(p.name for p in STYLES.iterdir() if (p / "style.json").exists())


def load(name=None):
    name = name or os.environ.get("VLOG_STYLE") or DEFAULT
    d = STYLES / name
    if not (d / "style.json").exists():
        raise SystemExit(f"unknown style '{name}' (have: {', '.join(names())})")
    s = json.loads((d / "style.json").read_text())
    s["name"] = name
    s["brief"] = (d / "brief.md").read_text().strip() if (d / "brief.md").exists() else ""
    if os.environ.get("VLOG_CHAPTER_CARDS") == "1":       # --chapter-cards: on top of any style
        s["chapter_cards"] = True
    return s


# ---------- speed ramps: 1× → up to 4× → 1×, smooth (cosine) ease in and out ----------
RAMP_MAX = 4.0
RAMP_MIN_GAIN = 1.4        # below this average speed a ramp isn't worth it: play the cut normally
RAMP_STEPS = 16


def ramp_target(source_s):
    """how long a ramp over this much source should last on screen (s)"""
    return min(4.0, max(2.5, source_s / 2.5))


def ramp_peak(source_s, timeline_s):
    """peak speed so the eased profile (¼ ease-in, ½ hold, ¼ ease-out) covers the source exactly:
    source = timeline × (0.25 + 0.75 × peak)"""
    return (source_s / timeline_s - 0.25) / 0.75


def ramp_source_max(timeline_s):
    return timeline_s * (0.25 + 0.75 * RAMP_MAX)


def ramp_segments(source_s, timeline_s):
    """[[source_from, source_to, speed], ...] (source times relative to the cut's start); each step lasts
    timeline_s / RAMP_STEPS on screen"""
    import math
    peak = ramp_peak(source_s, timeline_s)
    step = timeline_s / RAMP_STEPS
    speeds = []
    for k in range(RAMP_STEPS):
        u = (k + 0.5) / RAMP_STEPS
        e = min(u / 0.25, (1 - u) / 0.25, 1.0)          # 0 → 1 over the first and last quarter
        speeds.append(1 + (peak - 1) * (1 - math.cos(math.pi * e)) / 2)
    scale = source_s / sum(v * step for v in speeds)    # land exactly on the source length
    segs, x = [], 0.0
    for v in speeds:
        d = v * scale * step
        segs.append([round(x, 4), round(x + d, 4), round(v * scale, 4)])
        x += d
    return segs


def timeline_seconds(c):
    """how long a cut lasts on screen"""
    if c.get("timeline"):
        return float(c["timeline"])
    return (float(c["end"]) - float(c["start"])) / float(c.get("speed", 1.0))


if __name__ == "__main__":      # vlog_style.py NAME KEY → print one setting (for the shell script)
    import sys
    print(load(sys.argv[1])[sys.argv[2]])
