#!/usr/bin/env python3
"""Mix a BGM track under an already-rendered edit, using the edit plan to set levels per cut
(montage / b-roll / dialogue), with bar-aligned crossfade looping. Video is stream-copied.

usage: mix_bgm.py PLAN_fixed.json IN.mp4 MUSIC OUT.mp4 [--bpm auto|N] [--offset auto|SECONDS]
       mix_bgm.py --detect MUSIC      -> prints 'BPM FIRST_BEAT_S SCORE'"""
import json, subprocess, sys, wave
from fractions import Fraction
import numpy as np

FPS = Fraction(24000, 1001)
SR = 48000
GAIN_DB = {"montage": -4.0, "ambient": -9.0, "speech": -20.0}
RAMP = 0.4          # s, envelope transition
LEAD = 0.3          # s, start ducking this much before a dialogue cut
TAIL_SILENCE_DB = -45


def sh(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"FAILED: {' '.join(cmd)}\n{r.stderr[-1500:]}")
    return r


def detect_beat(music):
    """tempo (BPM) and time of the first beat (s) from the music itself (file tags can be wrong)"""
    sr, hop = 22050, 64
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", music, "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"],
                       capture_output=True)
    x = np.frombuffer(r.stdout, np.float32)[: sr * 150]          # first 2.5 min is plenty
    f = np.lib.stride_tricks.sliding_window_view(x, 1024)[::hop] * np.hanning(1024)
    S = np.abs(np.fft.rfft(f, axis=1))
    fr = np.fft.rfftfreq(1024, 1 / sr)
    e = np.log1p(10 * S[:, (fr >= 30) & (fr < 8000)]).sum(1)
    o = np.maximum(np.diff(e), 0)
    o = (o - o.mean()) / (o.std() + 1e-9)
    fps = sr / hop
    dur = len(o) / fps

    def fit(bpm):
        P = 60 / bpm
        n = int((dur - 1) / P)
        ph = np.arange(0, P, 0.004)
        idx = np.round((ph[:, None] + np.arange(n)[None, :] * P) * fps).astype(int)
        sc = o[np.clip(idx, 0, len(o) - 1)].mean(1)
        k = int(np.argmax(sc))
        return float(sc[k]), bpm, float(ph[k])

    coarse = [fit(b) for b in np.arange(70, 180, 0.5)]
    best = max(coarse)
    fine = [fit(b) for b in np.arange(best[1] - 0.6, best[1] + 0.6, 0.01)]
    s, bpm, ph = max(fine)
    # prefer a 80–160 BPM reading when the double/half tempo fits about as well
    for alt in (bpm * 2, bpm / 2):
        if 80 <= alt <= 160 and not 80 <= bpm <= 160:
            s2, b2, p2 = max(fit(b) for b in np.arange(alt - 0.3, alt + 0.3, 0.01))
            if s2 > 0.7 * s:
                s, bpm, ph = s2, b2, p2
    return round(bpm, 2), round(ph, 3), round(s, 2)


def main():
    if sys.argv[1] == "--detect":
        bpm, ph, s = detect_beat(sys.argv[2])
        print(f"{bpm} {ph} {s}")
        return
    plan_p, vid, music, out = sys.argv[1:5]
    bpm = sys.argv[sys.argv.index("--bpm") + 1] if "--bpm" in sys.argv else "auto"
    offset = sys.argv[sys.argv.index("--offset") + 1] if "--offset" in sys.argv else "0"
    if "auto" in (bpm, offset):
        d_bpm, d_ph, _ = detect_beat(music)
        bpm = d_bpm if bpm == "auto" else bpm
        offset = d_ph if offset == "auto" else offset
    bpm, offset = float(bpm), float(offset)
    plan = json.load(open(plan_p))

    # cut timeline exactly as render.py built it (frame-rounded durations)
    cuts, t = [], 0.0
    for sec in plan["structure"]:
        for c in sec["clips"]:
            sec_ = float(c["timeline"]) if c.get("timeline") else \
                (float(c["end"]) - float(c["start"])) / float(c.get("speed", 1.0))
            d = float(max(1, round(sec_ * FPS)) / FPS)
            role = c.get("audio", "speech" if c.get("subtitle") else "ambient")
            if c.get("duck"):
                role = "ambient"
            if c.get("ramp"):
                role = "montage"            # natural sound muted under a speed ramp: the music carries it
            cuts.append((t, t + d, role))
            if role == "speech" and c.get("audio_trail"):     # L-cut: stay ducked while the line finishes
                cuts.append((t + d, t + d + float(c["audio_trail"]), "speech"))
            t += d
    total = t

    # music: decode, drop trailing silence
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", music, "-f", "s16le", "-ac", "2", "-ar", str(SR), "-"],
                       capture_output=True)
    m = np.frombuffer(r.stdout, np.int16).reshape(-1, 2).astype(np.float32) / 32768.0
    level = np.abs(m).max(axis=1)
    thr = 10 ** (TAIL_SILENCE_DB / 20)
    last = np.nonzero(level > thr)[0][-1]
    m = m[int(round(offset * SR)):last + 1]   # --offset: start the song on its first beat

    # loop with bar-aligned equal-power crossfades
    bar = 4 * 60.0 / bpm
    xf = int(round(2 * bar * SR))
    loop_len = int(np.floor((len(m) / SR - 2 * bar) / bar) * bar * SR)  # cut point on a bar line, before the song's outro
    need = int(np.ceil(total * SR)) + SR
    w = np.linspace(0, np.pi / 2, xf)[:, None]
    bed = m[:loop_len + xf]
    while len(bed) < need:          # tail of bar loop_len.. crossfades into the song's first 2 bars
        mixed = bed[-xf:] * np.cos(w) + m[:xf] * np.sin(w)
        bed = np.concatenate([bed[:-xf], mixed, m[xf:loop_len + xf]])
    n = int(round(total * SR))
    bed = bed[:n]

    # gain envelope from the plan
    env_db = np.full(n, GAIN_DB["ambient"], np.float32)
    for s, e, role in sorted(cuts, key=lambda x: x[2] == "speech"):   # dialogue (and L-cut trails) win
        g = GAIN_DB.get(role, GAIN_DB["ambient"])
        a = max(0, int((s - (LEAD if role == "speech" else 0)) * SR))
        env_db[a:int(e * SR)] = g
    # smooth transitions (moving average over RAMP)
    k = int(RAMP * SR)
    kernel = np.ones(k, np.float32) / k
    env_lin = 10 ** (env_db / 20)
    env_s = np.convolve(env_lin, kernel, mode="same")
    # global fades: 1 s in, 4 s out
    fi, fo = SR, 4 * SR
    env_s[:fi] *= np.linspace(0, 1, fi)
    env_s[-fo:] *= np.linspace(1, 0, fo) ** 2
    bed = bed * env_s[:, None]

    tmp = out + ".bgm.wav"
    with wave.open(tmp, "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((np.clip(bed, -1, 1) * 32767).astype(np.int16).tobytes())

    sh(["ffmpeg", "-y", "-v", "error", "-i", vid, "-i", tmp,
        "-filter_complex", "[0:a]aresample=48000[d];[d][1:a]amix=inputs=2:duration=first:normalize=0,"
                           "alimiter=limit=0.89:level=false[a]",
        "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
        "-t", f"{total:.3f}", "-movflags", "+faststart", out])
    import os; os.remove(tmp)
    print(f"{out}: {total:.2f}s, music looped with {2*bar:.2f}s bar-aligned crossfades, "
          f"{sum(1 for c in cuts if c[2]=='speech')} dialogue stretches ducked to {GAIN_DB['speech']} dB")


if __name__ == "__main__":
    main()
