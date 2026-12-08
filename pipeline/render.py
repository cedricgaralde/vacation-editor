#!/usr/bin/env python3
"""Stage 4.5 + 5: validate/fix speech cuts, then render edit_plan into output/final.mp4.

One encode per cut. The vlog has no on-screen text.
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

ROOT = Path(os.environ["VLOG_RUN"])          # run folder: analysis/, plans, output/
FOOTAGE = Path(os.environ["VLOG_FOOTAGE"])   # read-only
OUT = ROOT / "output"
BUILD = OUT / "build"
FPS = Fraction(24000, 1001)
W, H = 1920, 1080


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


# ---------- render ----------
SR = 48000
# x264 (GPL) for the command line; NVIDIA's encoder for the app, whose bundled FFmpeg is LGPL-only
ENCODE = (["-c:v", "h264_nvenc", "-preset", "p6", "-tune", "hq", "-rc", "vbr", "-cq", "19", "-b:v", "0",
           "-g", "48", "-bf", "2"] if os.environ.get("VLOG_ENCODER") == "nvenc" else
          ["-c:v", "libx264", "-preset", "medium", "-crf", "18", "-x264-params", "keyint=48"])
TEXT_FADE_IN, TEXT_FADE_OUT, TEXT_SLIDE = 0.4, 0.5, 10        # s, s, px (rises into place while fading in)


def text_overlays(plan, tdir):
    """{cut index: [(png, start s, duration s)]}: Chapter Card on a section's first cut, Lower Third on its cut"""
    sys.path.insert(0, str(Path(__file__).parent))
    import text_overlays as tx
    out, n = {}, 0
    for si, sec in enumerate(plan["structure"]):
        for ci, c in enumerate(sec["clips"]):
            exact = timeline_of(c)
            busy_until = 0.0
            if ci == 0 and sec.get("chapter_card") and exact >= 1.6:
                name, _, sub = sec["section"].partition("—")
                png = tdir / f"card_{si:02d}.png"
                tx.chapter_card(name.strip(), sub.strip(), png)
                d = min(2.8, exact - 0.6)
                out.setdefault(n, []).append((png, 0.4, d))
                busy_until = 0.4 + d + 0.3
            if c.get("lower_third"):
                st = max(0.6, busy_until)
                d = min(3.0, exact - st - 0.2)
                if d >= 1.2:
                    png = tdir / f"label_{n:03d}.png"
                    tx.lower_third(c["lower_third"].strip(), png)
                    out.setdefault(n, []).append((png, st, d))
            n += 1
    return out


def timeline_of(c):
    """on-screen length of a cut, frame-exact"""
    if c.get("timeline"):
        sec = float(c["timeline"])
    else:
        sec = (float(c["end"]) - float(c["start"])) / float(c.get("speed", 1.0))
    return float(max(1, round(sec * FPS)) / FPS)


def vertical_clips():
    """clips filmed upright (after the phone's rotation flag)"""
    p = ROOT / "analysis" / f"clip_analysis_{os.environ.get('VLOG_VISION', 'claude')}.json"
    return {c["filename"] for c in json.loads(p.read_text()) if c.get("orientation") == "portrait"} if p.exists() else set()


# a vertical clip plays full-height in the middle, over an enlarged, blurred, slightly dimmed copy of itself
VERTICAL_FILL = (f"split[fg][bg];[bg]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
                 f"gblur=sigma=40,hue=s=0.85:b=-0.7[bgb];"     # LGPL filters (boxblur/eq are GPL-only)
                 f"[fg]scale={W}:{H}:force_original_aspect_ratio=decrease[fgs];"
                 f"[bgb][fgs]overlay=(W-w)/2:(H-h)/2:format=yuv420p10,")


def render_cut(i, c, seg_dir, overlays=(), vertical=False):
    src = FOOTAGE / c["file"]
    dur = float(c["end"]) - float(c["start"])
    speed = float(c.get("speed", 1.0))
    exact = timeline_of(c)
    nframes = round(exact * FPS)
    vout, aout = seg_dir / f"v{i:03d}.mp4", seg_dir / f"a{i:03d}.wav"

    vf = f"scale={W}:{H}:flags=lanczos:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,setsar=1"
    if c.get("grade"):   # 10-bit source -> 16-bit RGB -> correction + look -> BT.709 4:2:0
        sys.path.insert(0, str(Path(__file__).parent))
        import grade
        vf = (f"scale={W}:{H}:flags=lanczos:force_original_aspect_ratio=decrease:in_color_matrix=bt709:in_range=tv,"
              f"format=gbrp16le,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,setsar=1,{grade.grade_chain(c['grade'], c.get('look'))},"
              f"scale=out_color_matrix=bt709:out_range=tv,format=yuv420p")
    if speed != 1.0 and not c.get("ramp"):
        vf += f",setpts=PTS/{speed}"
    vf += f",fps={FPS.numerator}/{FPS.denominator}"
    if c.get("fade_in"):
        vf += f",fade=t=in:st=0:d={c['fade_in']}"
    if c.get("fade_out"):
        vf += f",fade=t=out:st={exact - c['fade_out']:.3f}:d={c['fade_out']}"
    cmd = ["ffmpeg", "-y", "-v", "error", "-hwaccel", "cuda", "-ss", f"{c['start']:.3f}", "-i", str(src)]
    for png, st, d in overlays:
        cmd += ["-loop", "1", "-t", f"{d:.3f}", "-i", str(png)]
    if vertical:
        vf = VERTICAL_FILL + vf
    if c.get("ramp"):    # speed ramp: eased constant-speed steps, joined back into one shot
        segs = c["ramp"]
        fc = f"[0:v:0]split={len(segs)}" + "".join(f"[s{k}]" for k in range(len(segs))) + ";"
        fc += "".join(f"[s{k}]trim=start={a:.4f}:end={b:.4f},setpts=(PTS-STARTPTS)/{v:.4f}[p{k}];"
                      for k, (a, b, v) in enumerate(segs))
        fc += "".join(f"[p{k}]" for k in range(len(segs))) + f"concat=n={len(segs)}:v=1:a=0,"
        fc += f"tpad=stop_mode=clone:stop_duration=0.3,{vf}[b0]"
    else:
        fc = f"[0:v:0]{vf}[b0]"
    for k, (png, st, d) in enumerate(overlays, 1):
        fc += (f";[{k}:v]format=rgba,fade=t=in:st=0:d={TEXT_FADE_IN}:alpha=1,"
               f"fade=t=out:st={max(0, d - TEXT_FADE_OUT):.3f}:d={TEXT_FADE_OUT}:alpha=1,setpts=PTS-STARTPTS+{st:.3f}/TB[t{k}];"
               f"[b{k-1}][t{k}]overlay=x=0:y='{TEXT_SLIDE}*max(0,1-max(0,t-{st:.3f})/{TEXT_FADE_IN})':"
               f"eval=frame:eof_action=pass[b{k}]")
    cmd += ["-filter_complex", fc, "-map", f"[b{len(overlays)}]"]
    cmd += ["-frames:v", str(nframes), "-an", *ENCODE,
            "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
            "-color_range", "tv", "-map_metadata", "-1", "-write_tmcd", "0", str(vout)]
    sh(cmd)

    # audio: natural sound, loudness by role, click-free edges; J/L-cuts reach `lead` s before / `trail` s after
    plain = speed == 1.0 and not c.get("ramp")
    lead = float(c.get("audio_lead", 0)) if plain else 0.0
    trail = float(c.get("audio_trail", 0)) if plain else 0.0
    span = exact + lead + trail
    if c.get("mute"):
        af = "volume=0"
    else:
        role = c.get("audio", "speech" if c.get("subtitle") else "ambient")
        if c.get("duck"):
            role = "ambient"
        target = {"speech": -16, "ambient": -27, "montage": -24}.get(role, -27)
        af = f"loudnorm=I={target}:TP=-2:LRA=11"
    af = "aresample=async=1:first_pts=0," + af
    if speed != 1.0 and not c.get("ramp"):
        af = f"atempo={speed}," + af
    fi = 0.25 if c.get("soft_head") else 0.04
    fo = 0.25 if c.get("soft_tail") else 0.08
    af += f",asetpts=N/SR/TB,afade=t=in:d={fi},apad,atrim=0:{span:.5f},afade=t=out:st={max(0, span-fo):.5f}:d={fo}"
    sh(["ffmpeg", "-y", "-v", "error", "-ss", f"{float(c['start']) - lead:.3f}", "-t", f"{dur + lead + trail + 0.5:.3f}",
        "-i", str(src), "-map", "0:a:0", "-af", af, "-ar", str(SR), "-ac", "2", "-c:a", "pcm_s16le", str(aout)])
    vd, ad = dur_of(vout, "v:0"), dur_of(aout, "a:0")
    if abs(vd - exact) > 0.05 or abs(ad - span) > 0.05:
        sys.exit(f"length mismatch on cut {i}: video {vd:.3f} (want {exact:.3f}), audio {ad:.3f} (want {span:.3f})")
    return vout, aout, exact, lead, trail


def assemble_audio(pieces, total, out):
    """lay every cut's sound on the timeline; J-cuts fade the next section's sound in under the outgoing cut,
    L-cuts let a line finish while the b-roll's own sound fades in under it (equal-power curves)"""
    import numpy as np, wave
    n = int(round(total * SR))
    mix = np.zeros((n + SR, 2), np.float32)
    t = 0.0
    for k, (wav, exact, lead, trail) in enumerate(pieces):
        with wave.open(str(wav)) as w:
            x = np.frombuffer(w.readframes(w.getnframes()), np.int16).reshape(-1, 2).astype(np.float32) / 32768
        env = np.ones(len(x), np.float32)
        L, main0 = int(lead * SR), int(lead * SR)
        if L:                                                    # J: rise in before the picture
            env[:L] *= np.sin(np.linspace(0, np.pi / 2, L))
        prev_trail = pieces[k - 1][3] if k else 0.0
        if prev_trail:                                           # under an L: rise in while the line finishes
            m = min(int(prev_trail * SR), len(x) - main0)
            env[main0:main0 + m] *= np.sin(np.linspace(0, np.pi / 2, m))
        main1 = main0 + int(round(exact * SR))
        next_lead = pieces[k + 1][2] if k + 1 < len(pieces) else 0.0
        if next_lead:                                            # the next section is leading in: make room
            m = min(int(next_lead * SR), main1)
            env[main1 - m:main1] *= np.cos(np.linspace(0, np.pi / 2, m))
        if trail:                                                # L: the line runs on, then a short fade
            m = min(int(min(0.3, trail) * SR), len(x))
            env[len(x) - m:] *= np.cos(np.linspace(0, np.pi / 2, m))
        at = int(round((t - lead) * SR))
        seg = x * env[:, None]
        a0, s0 = max(0, at), max(0, -at)
        e = min(len(mix), at + len(seg))
        if e > a0:
            mix[a0:e] += seg[s0:s0 + e - a0]
        t += exact
    mix = np.clip(mix[:n], -1, 1)
    with wave.open(str(out), "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((mix * 32767).astype(np.int16).tobytes())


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
    jobs = list(enumerate(c for sec in plan["structure"] for c in sec["clips"]))
    if preview:
        jobs = jobs[:preview]
    tdir = seg_dir / "text"
    tdir.mkdir()
    texts = text_overlays(plan, tdir)
    vert = vertical_clips()

    vids, pieces, total = [], [], 0.0
    for i, c in jobs:
        v, a, d, lead, trail = render_cut(i, c, seg_dir, texts.get(i, ()), c["file"] in vert)
        vids.append(v); pieces.append((a, d, lead, trail)); total += d
        extra = "".join([" ramp" if c.get("ramp") else "", f" J{lead:.1f}" if lead else "", f" L{trail:.1f}" if trail else "",
                         " +text" if texts.get(i) else "", " vertical" if c["file"] in vert else ""])
        print(f"  cut {i+1}/{len(jobs)} {c['file'][-28:]} {c['start']:.1f}-{c['end']:.1f} ({d:.2f}s){extra}", flush=True)

    (seg_dir / "concat.txt").write_text("".join(f"file '{v.name}'\n" for v in vids))
    video_only = seg_dir / "video.mp4"
    sh(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(seg_dir / "concat.txt"),
        "-c", "copy", str(video_only)])
    audio = seg_dir / "audio.wav"
    assemble_audio(pieces, total, audio)    # PCM, sample-exact: no AAC priming gaps between pieces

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
