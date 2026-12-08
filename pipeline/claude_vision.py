#!/usr/bin/env python3
"""Vision pass with Claude: each batch of clips' contact sheets is described into
analysis/raw/<clip>/vision_claude.json. Resumable; validates and retries.
Two routes (env VLOG_CLAUDE): cli = Claude Code headless (`claude -p`, the user's login);
api = the Anthropic API with ANTHROPIC_API_KEY (the app), images sent directly, JSON reply by schema.

usage: claude_vision.py [--batch 15] [--workers 3]
Needs: analysis/claude_vision_jobs.json (contact_sheets.py).
"""
import json, os, shutil, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))

ROOT = Path(os.environ["VLOG_RUN"])
RAW = ROOT / "analysis" / "raw"
args = sys.argv[1:]
BATCH = int(args[args.index("--batch") + 1]) if "--batch" in args else 15
WORKERS = int(args[args.index("--workers") + 1]) if "--workers" in args else 3

PROMPT = """You are doing the visual-analysis step of a travel-vlog editing pipeline: describe keyframes of video clips. Work only by viewing images and writing JSON files.

Input: {batch} — a list of clips. Each entry has "clip" (folder name), "duration" (s), "times" (keyframe timestamps in seconds, in order) and "sheets" (absolute paths to contact-sheet JPEGs). Each sheet tiles up to 12 keyframes, 3 per row, left-to-right then top-to-bottom, each labelled in yellow with its timestamp "t=..s".

For EVERY clip in the list: view its sheet(s) with the Read tool, then write {raw}/<clip>/vision_claude.json with exactly this structure:
{{"frames":[{{"time":<timestamp from the label>,"description":"<what is shown, concise, max 20 words, English>","shot_type":"extreme-wide|wide|medium|close-up|extreme-close-up","camera":"static|handheld|moving|pan","mood":"<1-3 words>","category":"food|scenery|people|daily|transport|activity","quality":<1-5 int: sharpness, exposure, composition; 1 = blurry/unusable>,"highlight":<1-5 int: how visually striking / good for an opening montage>}}, ...one object per keyframe, same count and order as "times"...],"summary":"<clip-level summary, max 25 words>","location_guess":"<short; use visible signage/landmarks, else 'unknown'>"}}
{notes}
Rules:
- One frame object per timestamp in "times". Judge camera from the frame (motion blur → moving/handheld).
- Be honest with quality: motion-blurred or badly framed frames get 1-2. Reserve highlight 5 for genuinely striking shots (landscapes, golden light, great moments).
- Write valid JSON (use the Write tool). Do not touch any other file; never read or modify the footage folder.
- Skip a clip only if its vision_claude.json already exists.

When finished, reply with the number of clips written."""


def valid(job):
    p = RAW / job["clip"] / "vision_claude.json"
    try:
        v = json.loads(p.read_text())
        return len(v["frames"]) == len(job["times"]) and all("quality" in f and "highlight" in f for f in v["frames"])
    except Exception:
        return False


FRAME = {"type": "object", "additionalProperties": False,
         "required": ["time", "description", "shot_type", "camera", "mood", "category", "quality", "highlight"],
         "properties": {"time": {"type": "number"}, "description": {"type": "string"},
                        "shot_type": {"type": "string", "enum": ["extreme-wide", "wide", "medium", "close-up", "extreme-close-up"]},
                        "camera": {"type": "string", "enum": ["static", "handheld", "moving", "pan"]},
                        "mood": {"type": "string"},
                        "category": {"type": "string", "enum": ["food", "scenery", "people", "daily", "transport", "activity"]},
                        "quality": {"type": "integer", "enum": [1, 2, 3, 4, 5]},
                        "highlight": {"type": "integer", "enum": [1, 2, 3, 4, 5]}}}
BATCH_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["clips"],
                "properties": {"clips": {"type": "array", "items": {
                    "type": "object", "additionalProperties": False,
                    "required": ["clip", "frames", "summary", "location_guess"],
                    "properties": {"clip": {"type": "string"}, "frames": {"type": "array", "items": FRAME},
                                   "summary": {"type": "string"}, "location_guess": {"type": "string"}}}}}}

API_PROMPT = """You are doing the visual-analysis step of a travel-vlog editing pipeline. Below are contact sheets of {n} video clips. Each sheet tiles up to 12 keyframes, 3 per row, left-to-right then top-to-bottom, each labelled in yellow with its timestamp "t=..s".

For EVERY clip, describe every keyframe listed for it (same count and order as its "times"), and reply with JSON:
- description: what is shown, concise, max 20 words, English
- shot_type, camera (judge from the frame: motion blur → moving/handheld), mood (1-3 words), category
- quality 1-5: sharpness, exposure, composition; 1 = blurry/unusable. Be honest: motion-blurred or badly framed frames get 1-2.
- highlight 1-5: how visually striking / good for an opening montage. Reserve 5 for genuinely striking shots (landscapes, golden light, great moments).
Per clip also: summary (max 25 words) and location_guess (short; use visible signage/landmarks, else "unknown").
{notes}"""


def run_batch_api(k, jobs):
    import claude_api
    notes = os.environ.get("VLOG_NOTES_TEXT", "").strip()
    notes = f"\nTrip notes from the filmmaker (use them for location_guess when they fit what you see):\n{notes}\n" if notes else ""
    content = [{"type": "text", "text": API_PROMPT.format(n=len(jobs), notes=notes)}]
    for j in jobs:
        content.append({"type": "text", "text": f'Clip "{j["clip"]}" ({j["duration"]:.1f} s), times: {j["times"]}'})
        content += [claude_api.image_block(sh) for sh in j["sheets"]]
    try:
        out, _ = claude_api.call_json(claude_api.VISION_MODEL, [{"role": "user", "content": content}],
                                      BATCH_SCHEMA, max_tokens=24000, label=f"vision batch {k}")
    except Exception as e:                               # the retry pass picks the batch up again
        print(f"  batch {k}: 0/{len(jobs)} clips described ({e})", flush=True)
        return 0
    by = {c["clip"]: c for c in out["clips"]}
    for j in jobs:
        c = by.get(j["clip"])
        if not c or len(c["frames"]) != len(j["times"]):
            continue
        for f, t in zip(c["frames"], j["times"]):        # trust our own timestamps over the labels' reading
            f["time"] = t
            for key in ("shot_type", "camera", "category"):
                f[key] = f[key].lower()
        (RAW / j["clip"] / "vision_claude.json").write_text(json.dumps(
            {"frames": c["frames"], "summary": c["summary"], "location_guess": c["location_guess"]}, ensure_ascii=False))
    ok = sum(valid(j) for j in jobs)
    print(f"  batch {k}: {ok}/{len(jobs)} clips described", flush=True)
    return ok


def run_batch(k, jobs):
    if os.environ.get("VLOG_CLAUDE") == "api":
        return run_batch_api(k, jobs)
    bp = ROOT / "analysis" / f"claude_vision_batch_{k}.json"
    bp.write_text(json.dumps(jobs, indent=1))
    notes = os.environ.get("VLOG_NOTES_TEXT", "").strip()
    notes = f"\nTrip notes from the filmmaker (use them for location_guess when they fit what you see):\n{notes}\n" if notes else ""
    prompt = PROMPT.format(batch=bp, raw=RAW, notes=notes)
    r = subprocess.run([shutil.which("claude") or "claude", "-p", prompt, "--allowedTools", "Read", "Write",
                        "--permission-mode", "acceptEdits", "--output-format", "text"],
                       cwd=ROOT, capture_output=True, text=True, timeout=3600)
    ok = sum(valid(j) for j in jobs)
    print(f"  batch {k}: {ok}/{len(jobs)} clips described" + (f" (claude exit {r.returncode})" if r.returncode else ""),
          flush=True)
    return ok


def main():
    jobs = json.loads((ROOT / "analysis" / "claude_vision_jobs.json").read_text())
    for attempt in range(3):
        todo = [j for j in jobs if not valid(j)]
        for j in todo:   # drop broken partial output so it gets redone
            (RAW / j["clip"] / "vision_claude.json").unlink(missing_ok=True)
        if not todo:
            break
        print(f"vision pass {attempt + 1}: {len(todo)} clips to describe", flush=True)
        batches = [todo[i:i + BATCH] for i in range(0, len(todo), BATCH)]
        with ThreadPoolExecutor(WORKERS) as ex:
            list(ex.map(lambda kb: run_batch(*kb), enumerate(batches)))
    missing = [j["clip"] for j in jobs if not valid(j)]
    print(f"vision: {len(jobs) - len(missing)}/{len(jobs)} clips done")
    if missing:
        sys.exit(f"vision incomplete, rerun to resume: {missing[:10]}")


if __name__ == "__main__":
    main()
