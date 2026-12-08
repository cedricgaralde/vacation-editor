#!/usr/bin/env python3
"""Stage 4.5 + 5: validate/fix speech cuts, then render edit_plan into output/final.mp4.

One encode per cut (title overlay done in the same pass, skill pitfall #32).
Video: frame-exact segments -> concat demuxer copy.
Audio: per-segment WAV padded/trimmed to exact video length -> concat filter (pitfall #29).
Footage is read-only.

usage: render.py PLAN.json --out NAME.mp4 [--preview N] [--fix-only]
  --preview N renders only the first N cuts; --fix-only writes PLAN_fixed.json and stops
"""
import os
import json, subprocess, sys, shutil
from fractions import Fraction
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageFilter

ROOT = Path(os.environ["VLOG_RUN"])          # run folder: analysis/, plans, output/
FOOTAGE = Path(os.environ["VLOG_FOOTAGE"])   # read-only
OUT = ROOT / "output"
BUILD = OUT / "build"
FPS = Fraction(24000, 1001)
W, H = 1920, 1080
FONT_TITLE = "/usr/share/fonts/noto/NotoSans-Bold.ttf"
FONT_SUB = "/usr/share/fonts/noto/NotoSerif-Italic.ttf"
TITLE_SECS = 2.6


def sh(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"FAILED: {' '.join(map(str, cmd))}\n{r.stderr[-2000:]}")
    return r


def dur_of(p, stream):
    r = sh(["ffprobe", "-v", "error", "-select_streams", stream, "-show_entries", "stream=duration",
            "-of", "csv=p=0", str(p)])
    return float(r.stdout.strip())


# ---------- stage 4.5: speech-cut validation (from SKILL.md) ----------
def speech_data():
    data = {}
    for c in json.loads((ROOT / "analysis" / f"clip_analysis_{os.environ.get('VLOG_VISION', 'claude')}.json").read_text()):
        if c["audio"]["has_speech"]:
            data[c["filename"]] = [(s["start"], s["end"], s["text"]) for s in c["audio"]["transcript"]]
    return data


def is_speech_cut(c):
    """Only cuts meant to carry dialogue are held to the no-truncation rule; in b-roll /
    montage cuts, speech is background ambience (rendered at ambient loudness)."""
    return not c.get("mute") and not c.get("duck") and c.get("audio", "speech" if c.get("subtitle") else "ambient") == "speech"


def validate_speech(clips, sd):
    issues = []
    for c in clips:
        if not is_speech_cut(c):
            continue
        cs, ce = c["start"], c["end"]
        for ss, se, txt in sd.get(c["file"], []):
            if ss < ce and se > cs:
                if ss < cs - 0.3 and not c.get("soft_head"):
                    issues.append(f"head-cut {c['file']} @{cs}: \"{txt}\" starts {ss}")
                if se > ce + 0.5 and not c.get("soft_tail"):
                    issues.append(f"tail-cut {c['file']} @{ce}: \"{txt}\" ends {se}")
    return issues


def _inside(t, segs, margin):
    return any(ss + margin < t < se - margin for ss, se, _ in segs)


def fix_speech_cuts(plan, sd, margin=0.3, max_extend=4.0):
    """Skill's auto-fix, made non-cascading and edge-by-edge. Each edge that cuts a sentence
    is moved to the sentence boundary (measured from the ORIGINAL edge — the skill's version
    chains through continuous chatter and turns a 4 s cut into 17 s). If that fix needs more
    than max_extend, or the new edge would itself land inside another sentence, the edge is
    kept and marked soft (longer audio fade) — the dialogue stays at full speech level."""
    fixes = []
    for sec in plan["structure"]:
        for c in sec["clips"]:
            if not is_speech_cut(c):
                continue
            cs0, ce0 = float(c["start"]), float(c["end"])
            segs = sd.get(c["file"], [])
            cs, ce = cs0, ce0
            head = [ss for ss, se, _ in segs if ss < cs0 - margin < se]
            if head:
                cand = max(0, min(head) - 0.1)
                if cs0 - cand <= max_extend and not _inside(cand, segs, 0.05):
                    cs = cand
                else:
                    c["soft_head"] = True
            tail = [se for ss, se, _ in segs if ss < ce0 + margin < se]
            if tail:
                cand = max(tail) + 0.2
                if cand - ce0 <= max_extend and not _inside(cand, segs, 0.05):
                    ce = cand
                else:
                    c["soft_tail"] = True
            if (cs, ce) != (cs0, ce0):
                fixes.append(f"trim  {c['file']} {cs0}-{ce0} -> {cs:.2f}-{ce:.2f}")
            if c.get("soft_head") or c.get("soft_tail"):
                fixes.append(f"soft  {c['file']} {cs:.2f}-{ce:.2f} (continuous chatter at "
                             f"{'head ' if c.get('soft_head') else ''}{'tail' if c.get('soft_tail') else ''}: 0.25 s fade, dialogue kept)")
            c["start"], c["end"] = round(cs, 2), round(ce, 2)
    return fixes


# ---------- titles ----------
def title_png(text, sub, path):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ft = ImageFont.truetype(FONT_TITLE, 84)
    fs = ImageFont.truetype(FONT_SUB, 40)
    d = ImageDraw.Draw(img)
    tw = d.textbbox((0, 0), text, font=ft)
    sw = d.textbbox((0, 0), sub, font=fs) if sub else (0, 0, 0, 0)
    x, y = 120, H - 300
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    sd.text((x + 3, y + 3), text, font=ft, fill=(0, 0, 0, 200))
    if sub:
        sd.text((x + 3, y + 3 + tw[3] + 22), sub, font=fs, fill=(0, 0, 0, 200))
    shadow = shadow.filter(ImageFilter.GaussianBlur(8))
    img = Image.alpha_composite(img, shadow)
    d = ImageDraw.Draw(img)
    d.text((x, y), text, font=ft, fill=(255, 255, 255, 245))
    if sub:
        d.text((x, y + tw[3] + 22), sub, font=fs, fill=(255, 255, 255, 220))
    img.save(path)


# ---------- render ----------
def render_cut(i, c, title, seg_dir):
    src = FOOTAGE / c["file"]
    dur = float(c["end"]) - float(c["start"])
    speed = float(c.get("speed", 1.0))
    nframes = max(1, round(dur / speed * FPS))
    exact = float(nframes / FPS)
    vout, aout = seg_dir / f"v{i:03d}.mp4", seg_dir / f"a{i:03d}.wav"

    vf = f"scale={W}:{H}:flags=lanczos:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,setsar=1"
    if c.get("grade"):   # 10-bit source -> 16-bit RGB -> correction + look -> BT.709 4:2:0
        sys.path.insert(0, str(Path(__file__).parent))
        import grade
        vf = (f"scale={W}:{H}:flags=lanczos:force_original_aspect_ratio=decrease:in_color_matrix=bt709:in_range=tv,"
              f"format=gbrp16le,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,setsar=1,{grade.grade_chain(c['grade'], c.get('look'))},"
              f"scale=out_color_matrix=bt709:out_range=tv,format=yuv420p")
    if speed != 1.0:
        vf += f",setpts=PTS/{speed}"
    vf += f",fps={FPS.numerator}/{FPS.denominator}"
    if c.get("fade_in"):
        vf += f",fade=t=in:st=0:d={c['fade_in']}"
    if c.get("fade_out"):
        vf += f",fade=t=out:st={exact - c['fade_out']:.3f}:d={c['fade_out']}"
    cmd = ["ffmpeg", "-y", "-v", "error", "-hwaccel", "cuda", "-ss", f"{c['start']:.3f}", "-i", str(src)]
    if title:
        tsec = min(TITLE_SECS, exact)
        cmd += ["-loop", "1", "-t", f"{tsec:.2f}", "-i", str(title)]
        fc = (f"[0:v:0]{vf}[b];[1:v]format=rgba,fade=t=in:st=0:d=0.4:alpha=1,"
              f"fade=t=out:st={max(0, tsec-0.5):.2f}:d=0.5:alpha=1[t];[b][t]overlay=0:0:eof_action=pass[v]")
        cmd += ["-filter_complex", fc, "-map", "[v]"]
    else:
        cmd += ["-map", "0:v:0", "-vf", vf]
    cmd += ["-frames:v", str(nframes), "-an", "-c:v", "libx264", "-preset", "medium", "-crf", "18",
            "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
            "-color_range", "tv", "-x264-params", "keyint=48", "-map_metadata", "-1", "-write_tmcd", "0", str(vout)]
    sh(cmd)

    # audio: natural sound, loudness by role, click-free edges, exact length
    if c.get("mute"):
        af = "volume=0"
    else:
        role = c.get("audio", "speech" if c.get("subtitle") else "ambient")
        if c.get("duck"):
            role = "ambient"
        target = {"speech": -16, "ambient": -27, "montage": -24}.get(role, -27)
        af = f"loudnorm=I={target}:TP=-2:LRA=11"
    af = "aresample=async=1:first_pts=0," + af
    if speed != 1.0:
        af = f"atempo={speed}," + af
    fi = 0.25 if c.get("soft_head") else 0.04
    fo = 0.25 if c.get("soft_tail") else 0.08
    af += f",asetpts=N/SR/TB,afade=t=in:d={fi},apad,atrim=0:{exact:.5f},afade=t=out:st={max(0, exact-fo):.5f}:d={fo}"
    sh(["ffmpeg", "-y", "-v", "error", "-ss", f"{c['start']:.3f}", "-t", f"{dur + 0.5:.3f}", "-i", str(src),
        "-map", "0:a:0", "-af", af, "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(aout)])
    vd, ad = dur_of(vout, "v:0"), dur_of(aout, "a:0")
    if abs(vd - ad) > 0.05:
        sys.exit(f"A/V length mismatch on cut {i}: v={vd:.3f} a={ad:.3f}")
    return vout, aout, exact


def main():
    plan_path = Path(sys.argv[1])
    preview = int(sys.argv[sys.argv.index("--preview") + 1]) if "--preview" in sys.argv else None
    plan = json.loads(plan_path.read_text())

    sd = speech_data()
    all_clips = [c for s in plan["structure"] for c in s["clips"]]
    issues = validate_speech(all_clips, sd)
    # beat-locked plans were built from an already speech-fixed plan; moving edges would knock cuts off the beat
    locked = plan.get("beat_locked") or plan.get("speech_fixed")
    fixes = [] if locked else fix_speech_cuts(plan, sd)
    issues2 = [x for x in validate_speech([c for s in plan["structure"] for c in s["clips"] if not c.get("duck")], sd)]
    print(f"speech check: {len(issues)} issues, {len(fixes)} auto-fixed, {len(issues2)} remaining")
    for f in fixes:
        print("  fix", f)
    if issues2 and locked:
        print("  (locked plan, reported only)\n  " + "\n  ".join(issues2))
    elif issues2:
        sys.exit("unfixed speech cuts:\n" + "\n".join(issues2))
    (plan_path.with_name(plan_path.stem + "_fixed.json")).write_text(json.dumps(plan, ensure_ascii=False, indent=2))
    if "--fix-only" in sys.argv:
        return

    BUILD.mkdir(parents=True, exist_ok=True)
    seg_dir = BUILD / (("preview_" if preview else "segments_") + plan_path.stem)
    if seg_dir.exists():
        shutil.rmtree(seg_dir)
    seg_dir.mkdir(parents=True)
    tdir = BUILD / "titles"
    tdir.mkdir(exist_ok=True)

    jobs, n = [], 0
    for si, sec in enumerate(plan["structure"]):
        title = None
        if sec.get("title_card", True) and not sec.get("montage"):
            name, _, sub = sec["section"].partition("—")
            title = tdir / f"title_{si:02d}.png"
            title_png(name.strip(), sub.strip(), title)
        for ci, c in enumerate(sec["clips"]):
            jobs.append((n, c, title if ci == 0 else None))
            n += 1
    if preview:
        jobs = jobs[:preview]

    vids, auds, total = [], [], 0.0
    for i, c, t in jobs:
        v, a, d = render_cut(i, c, t, seg_dir)
        vids.append(v); auds.append(a); total += d
        print(f"  cut {i+1}/{len(jobs)} {c['file'][:24]} {c['start']:.1f}-{c['end']:.1f} ({d:.2f}s)", flush=True)

    (seg_dir / "concat.txt").write_text("".join(f"file '{v.name}'\n" for v in vids))
    video_only = seg_dir / "video.mp4"
    sh(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(seg_dir / "concat.txt"),
        "-c", "copy", str(video_only)])
    # audio concat filter, in batches to keep the command line sane
    alist = seg_dir / "audio_list.txt"
    alist.write_text("".join(f"file '{a.name}'\n" for a in auds))
    audio = seg_dir / "audio.wav"
    sh(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(alist),
        "-c:a", "pcm_s16le", str(audio)])   # PCM: sample-exact, no AAC priming gaps between pieces

    name = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else "final.mp4"
    final = OUT / (f"preview_{name}" if preview else name)
    bgm = plan.get("bgm_file")
    if bgm:
        vol = plan.get("bgm_volume", 0.12)
        sh(["ffmpeg", "-y", "-v", "error", "-i", str(video_only), "-i", str(audio), "-stream_loop", "-1", "-i", bgm,
            "-filter_complex", f"[2:a]volume={vol},afade=t=out:st={total-3:.2f}:d=3[b];[1:a][b]amix=inputs=2:duration=first:normalize=0[a]",
            "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
            "-t", f"{total:.3f}", "-movflags", "+faststart", str(final)])
    else:
        sh(["ffmpeg", "-y", "-v", "error", "-i", str(video_only), "-i", str(audio), "-map", "0:v", "-map", "1:a",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-t", f"{total:.3f}", "-movflags", "+faststart", str(final)])

    # verification (skill: check frames + A/V length)
    vd, ad = dur_of(final, "v:0"), dur_of(final, "a:0")
    r = sh(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v:0",
            "-show_entries", "stream=nb_read_packets", "-of", "csv=p=0", str(final)])
    print(f"\n{final}: {len(jobs)} cuts, video {vd:.2f}s, audio {ad:.2f}s, frames {r.stdout.strip()} "
          f"(expected ~{round(total*FPS)}), avg cut {total/len(jobs):.2f}s")


if __name__ == "__main__":
    main()
