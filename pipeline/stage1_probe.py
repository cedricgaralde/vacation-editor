#!/usr/bin/env python3
"""Stage 1 + ffmpeg half of stage 3: per-clip metadata, 16k mono audio, volume,
keyframes (720p JPEG) and a motion profile (for shaky-start detection).
Footage is opened read-only; all output goes to analysis/raw/<stem>/."""
import os
import json, shutil, subprocess, sys, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import clips as clipnames
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(os.environ["VLOG_RUN"])          # run folder: analysis/, plans, output/
FOOTAGE = Path(os.environ["VLOG_FOOTAGE"])   # read-only
OUT = ROOT / "analysis" / "raw"
MOTION_FPS = 4
MW, MH = 64, 36


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, **kw)


def probe(f):
    r = run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(f)])
    if r.returncode:
        return None
    d = json.loads(r.stdout)
    v = next((s for s in d.get("streams", []) if s["codec_type"] == "video" and s["codec_name"] != "mjpeg"), None)
    a = next((s for s in d.get("streams", []) if s["codec_type"] == "audio"), None)
    if not v or "duration" not in d.get("format", {}):
        return None
    w, h = int(v["width"]), int(v["height"])
    # phones store vertical video as landscape pixels plus a rotation flag: the picture plays as it is shown
    rot = next((int(float(sd.get("rotation", 0))) for sd in v.get("side_data_list", []) if "rotation" in sd),
               int(float(v.get("tags", {}).get("rotate", 0))))
    if abs(rot) % 180 == 90:
        w, h = h, w
    return {
        "rotation": rot,
        "filename": clipnames.name(f, FOOTAGE),
        "duration": round(float(d["format"]["duration"]), 3),
        "width": w, "height": h,
        "resolution": f"{w}x{h}",
        "orientation": "portrait" if h > w else "landscape",
        "fps": v.get("r_frame_rate"),
        "has_audio": a is not None,
        "creation_time": d["format"].get("tags", {}).get("creation_time"),
    }


def frame_times(dur):
    if dur <= 20:
        ts = [0.3, dur / 2, max(0.0, dur - 0.5)]
    elif dur <= 60:
        ts = [0.3] + [dur * k / 4 for k in (1, 2, 3)] + [dur - 0.5]
    else:
        ts = [0.3] + [float(t) for t in range(15, int(dur), 15)] + [dur - 0.5]
    return [round(t, 2) for t in ts]


def process(f):
    d = OUT / clipnames.raw_name(clipnames.name(f, FOOTAGE))
    meta_path = d / "meta.json"
    if meta_path.exists():
        m = json.loads(meta_path.read_text())
        if "rotation" not in m and not m.get("broken"):      # cached before rotation was read: re-check shape
            p = probe(f)
            if p:
                m.update({k: p[k] for k in ("rotation", "width", "height", "resolution", "orientation")})
                meta_path.write_text(json.dumps(m, ensure_ascii=False))
        return m
    m = probe(f)
    if m is None:
        return {"filename": clipnames.name(f, FOOTAGE), "broken": True}
    d.mkdir(parents=True, exist_ok=True)
    (d / "frames").mkdir(exist_ok=True)

    # audio: 16k mono wav + volumedetect
    if m["has_audio"]:
        wav = d / "audio.wav"
        run(["ffmpeg", "-y", "-v", "error", "-i", str(f), "-map", "0:a:0", "-vn",
             "-acodec", "pcm_s16le", "-ar", "16000", "-ac", "1", str(wav)])
        r = run(["ffmpeg", "-i", str(wav), "-af", "volumedetect", "-f", "null", "-"], text=True)
        mv = re.search(r"mean_volume: ([-\d.]+)", r.stderr)
        xv = re.search(r"max_volume: ([-\d.]+)", r.stderr)
        m["mean_volume_db"] = float(mv.group(1)) if mv else None
        m["max_volume_db"] = float(xv.group(1)) if xv else None
        # per-second loudness (for dead-air detection)
        r = run(["ffmpeg", "-i", str(wav), "-af",
                 "asetnsamples=16000,astats=metadata=1:reset=1,ametadata=print:key=lavfi.astats.Overall.RMS_level",
                 "-f", "null", "-"], text=True)
        m["rms_per_sec"] = [float(x) if x not in ("-inf", "inf") else -100.0
                            for x in re.findall(r"RMS_level=([-\w.]+)", r.stderr)]

    # keyframes
    frames = []
    for i, t in enumerate(frame_times(m["duration"])):
        jp = d / "frames" / f"f{i:02d}_{t:07.2f}.jpg"
        run(["ffmpeg", "-y", "-v", "error", "-ss", str(t), "-i", str(f), "-map", "0:v:0", "-frames:v", "1",
             "-vf", "scale='if(gt(iw,ih),1280,-2)':'if(gt(iw,ih),-2,1280)'", "-q:v", "3", str(jp)])
        if jp.exists():
            frames.append({"time": t, "path": str(jp.relative_to(ROOT))})
    m["frames"] = frames

    # motion profile: mean abs diff between consecutive tiny gray frames
    r = run(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-i", str(f), "-map", "0:v:0", "-an",
             "-vf", f"fps={MOTION_FPS},scale={MW}:{MH},format=gray", "-f", "rawvideo", "-"])
    raw = r.stdout
    n = MW * MH
    prev, motion = None, []
    for k in range(len(raw) // n):
        cur = raw[k * n:(k + 1) * n]
        if prev is not None:
            motion.append(round(sum(abs(a - b) for a, b in zip(cur, prev)) / n, 2))
        prev = cur
    m["motion_fps"] = MOTION_FPS
    m["motion"] = motion

    meta_path.write_text(json.dumps(m, ensure_ascii=False))
    return m


def sync_with_footage(files):
    """Keep the analysis in step with the footage folder: a clip that disappeared has its analysis moved to
    analysis/removed/ (restored if the clip comes back), so later steps and the planner never see it."""
    removed = ROOT / "analysis" / "removed"
    stems = {clipnames.raw_name(clipnames.name(f, FOOTAGE)) for f in files}
    for d in sorted(removed.iterdir()) if removed.exists() else []:
        if d.name in stems and not (OUT / d.name).exists():
            d.rename(OUT / d.name)
            print(f"clip is back, analysis restored: {d.name}")
    gone = [d for d in sorted(OUT.iterdir()) if d.is_dir() and d.name not in stems]
    for d in gone:
        removed.mkdir(parents=True, exist_ok=True)
        if (removed / d.name).exists():
            shutil.rmtree(removed / d.name)
        d.rename(removed / d.name)
    if gone:
        print(f"{len(gone)} clip(s) no longer in the footage folder, analysis set aside: "
              + ", ".join(d.name for d in gone))


def main():
    files = clipnames.find(FOOTAGE)
    OUT.mkdir(parents=True, exist_ok=True)
    sync_with_footage(files)
    done = 0
    results = []
    with ThreadPoolExecutor(max_workers=6) as ex:
        for m in ex.map(process, files):
            done += 1
            results.append(m)
            tag = "BROKEN" if m.get("broken") else f'{m["duration"]:.1f}s {m["orientation"]}'
            print(f"[{done}/{len(files)}] {m['filename']} {tag}", flush=True)
    (ROOT / "analysis" / "inventory.json").write_text(json.dumps(results, ensure_ascii=False, indent=1))
    ok = [m for m in results if not m.get("broken")]
    print(f"\nclips={len(ok)} broken={len(results)-len(ok)} "
          f"total={sum(m['duration'] for m in ok)/60:.1f} min "
          f"landscape={sum(m['orientation']=='landscape' for m in ok)} portrait={sum(m['orientation']=='portrait' for m in ok)}")


if __name__ == "__main__":
    main()
