#!/usr/bin/env python3
"""Stage 3a: ASR with faster-whisper (large-v3, CUDA). Language auto-detected.
Gated by volume (-40 dB) and VAD to avoid Whisper hallucinations on ambient audio."""
import json, os, sys, glob
from pathlib import Path

# make pip-installed CUDA libs visible to CTranslate2
import site
for sp in site.getsitepackages():
    for lib in glob.glob(os.path.join(sp, "nvidia", "*", "lib")):
        os.environ["LD_LIBRARY_PATH"] = lib + ":" + os.environ.get("LD_LIBRARY_PATH", "")
if os.environ.get("_ASR_REEXEC") != "1":
    os.environ["_ASR_REEXEC"] = "1"
    os.execv(sys.executable, [sys.executable] + sys.argv)

import wave
import numpy as np
from faster_whisper import WhisperModel


def load_wav(p):
    with wave.open(str(p)) as w:
        return np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768.0

ROOT = Path(os.environ["VLOG_RUN"])          # run folder: analysis/, plans, output/
RAW = ROOT / "analysis" / "raw"
HALLUCINATIONS = ("thank you for watching", "thanks for watching", "subscribe", "字幕", "請不吝", "谢谢观看")


def main():
    model = WhisperModel("large-v3", device="cuda", compute_type="float16")
    dirs = sorted(d for d in RAW.iterdir() if (d / "meta.json").exists())
    for i, d in enumerate(dirs, 1):
        out = d / "transcript.json"
        if out.exists():
            continue
        meta = json.loads((d / "meta.json").read_text())
        wav = d / "audio.wav"
        res = {"language": None, "segments": []}
        if wav.exists() and meta["duration"] >= 1.0 and (meta.get("max_volume_db") or -100) > -35:
            segs, info = model.transcribe(load_wav(wav), vad_filter=True, beam_size=5,
                                          condition_on_previous_text=False,
                                          vad_parameters={"min_silence_duration_ms": 500})
            res["language"] = info.language
            res["language_prob"] = round(info.language_probability, 2)
            rms = meta.get("rms_per_sec", [])
            for s in segs:
                t = s.text.strip()
                if not t or s.no_speech_prob > 0.6 or s.avg_logprob < -1.0:
                    continue
                if any(h in t.lower() for h in HALLUCINATIONS):
                    continue
                window = rms[int(s.start):int(s.end) + 1] or [-100]
                if max(window) < -40:   # skill pitfall #10: drop text over near-silence
                    continue
                res["segments"].append({"start": round(s.start, 2), "end": round(s.end, 2), "text": t})
        out.write_text(json.dumps(res, ensure_ascii=False))
        print(f"[{i}/{len(dirs)}] {d.name} lang={res['language']} segs={len(res['segments'])}", flush=True)


if __name__ == "__main__":
    main()
