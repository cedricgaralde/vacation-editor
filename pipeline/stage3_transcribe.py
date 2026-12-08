#!/usr/bin/env python3
"""Stage 3a: ASR with faster-whisper (large-v3, CUDA). Language auto-detected.
Gated by volume (-40 dB) and VAD to avoid Whisper hallucinations on ambient audio."""
import json, os, sys
from pathlib import Path

# make the CUDA libraries visible to CTranslate2 (Setup's download, or the venv's pip-installed ones).
# Linux reads LD_LIBRARY_PATH only at start, so re-run once with it set; Windows needs the DLL folders added.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import runtime
if sys.platform == "win32":
    for lib in runtime.cuda_lib_dirs():
        os.add_dll_directory(lib)
        os.environ["PATH"] = lib + os.pathsep + os.environ.get("PATH", "")
elif os.environ.get("_ASR_REEXEC") != "1":
    have = os.environ.get("LD_LIBRARY_PATH", "").split(":")
    os.environ["LD_LIBRARY_PATH"] = ":".join([d for d in runtime.cuda_lib_dirs() if d not in have] + [p for p in have if p])
    os.environ["_ASR_REEXEC"] = "1"
    os.execv(sys.executable, [sys.executable] + sys.orig_argv[1:])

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
    model = WhisperModel(os.environ.get("VLOG_WHISPER_MODEL") or runtime.whisper_model(), device="cuda", compute_type="float16")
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
