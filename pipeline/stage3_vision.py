#!/usr/bin/env python3
"""Stage 3c: vision analysis of extracted keyframes via z.ai (OpenAI-compatible).
Key is read from env ZAI_API_KEY; never written to disk."""
import base64, json, os, re, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from openai import OpenAI

ROOT = Path(os.environ["VLOG_RUN"])          # run folder: analysis/, plans, output/
RAW = ROOT / "analysis" / "raw"
MODEL = "glm-4.6v-flash"
MAX_IMGS = 8
WORKERS = int(os.environ.get("VISION_WORKERS", "2"))

client = OpenAI(api_key=os.environ["ZAI_API_KEY"], base_url="https://api.z.ai/api/paas/v4",
                timeout=90, max_retries=0)

PROMPT = """These {n} images are keyframes from ONE travel-vlog clip, in time order, at these timestamps (seconds): {times}.
For EACH frame return an object with:
- "time": the timestamp
- "description": what is shown, concise (max 20 words, English)
- "shot_type": one of "extreme-wide","wide","medium","close-up","extreme-close-up"
- "camera": one of "static","handheld","moving","pan"
- "mood": 1-3 words
- "category": one of "food","scenery","people","daily","transport","activity"
- "quality": 1-5 (sharpness, exposure, composition; 1 = blurry/shaky/unusable)
- "highlight": 1-5 (how visually striking / good for an opening montage)
Then a clip-level "summary" (max 25 words) and "location_guess" (short, or "unknown").
Reply with ONLY JSON: {{"frames":[...],"summary":"...","location_guess":"..."}}"""


def b64(p):
    return base64.b64encode((ROOT / p).read_bytes()).decode()


def ask(frames):
    content = [{"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64(f['path'])}"}} for f in frames]
    content.append({"type": "text", "text": PROMPT.format(n=len(frames), times=[f["time"] for f in frames])})
    for attempt in range(5):
        try:
            r = client.chat.completions.create(model=MODEL, messages=[{"role": "user", "content": content}],
                                               max_tokens=2000, temperature=0.2)
            txt = r.choices[0].message.content or ""
            return json.JSONDecoder().raw_decode(txt[txt.index("{"):])[0]
        except Exception as e:
            wait = min(60, 5 * 2 ** attempt)
            print(f"   retry {attempt+1} in {wait}s: {str(e)[:160]}", flush=True)
            time.sleep(wait)
    raise RuntimeError("vision failed")


def process(d):
    out = d / "vision.json"
    if out.exists():
        return d.name, "cached"
    meta = json.loads((d / "meta.json").read_text())
    frames = meta.get("frames", [])
    if not frames or meta["duration"] < 1.5 or (meta.get("orientation") == "portrait" and os.environ.get("VLOG_SKIP_VERTICAL") == "1"):
        return d.name, "skipped"
    result = {"frames": [], "summary": "", "location_guess": ""}
    for k in range(0, len(frames), MAX_IMGS):
        try:
            part = ask(frames[k:k + MAX_IMGS])
        except RuntimeError:
            return d.name, "FAILED (will retry on next run)"
        result["frames"] += part.get("frames", [])
        result["summary"] = (result["summary"] + " " + part.get("summary", "")).strip()
        if not result["location_guess"] or result["location_guess"] == "unknown":
            result["location_guess"] = part.get("location_guess", "")
    out.write_text(json.dumps(result, ensure_ascii=False))
    return d.name, result["summary"][:80]


def main():
    dirs = sorted(d for d in RAW.iterdir() if (d / "meta.json").exists())
    if len(sys.argv) > 1:
        dirs = [d for d in dirs if d.name in sys.argv[1:]]
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        for i, (name, msg) in enumerate(ex.map(process, dirs), 1):
            print(f"[{i}/{len(dirs)}] {name}: {msg}", flush=True)


if __name__ == "__main__":
    main()
