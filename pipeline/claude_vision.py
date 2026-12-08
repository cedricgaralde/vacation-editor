#!/usr/bin/env python3
"""Vision pass with Claude Code in headless mode (`claude -p`): each batch of clips' contact sheets is
described into analysis/raw/<clip>/vision_claude.json. Resumable; validates and retries.

usage: claude_vision.py [--batch 15] [--workers 3]
Needs: analysis/claude_vision_jobs.json (contact_sheets.py) and the `claude` CLI, logged in.
"""
import json, os, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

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


def run_batch(k, jobs):
    bp = ROOT / "analysis" / f"claude_vision_batch_{k}.json"
    bp.write_text(json.dumps(jobs, indent=1))
    notes = os.environ.get("VLOG_NOTES_TEXT", "").strip()
    notes = f"\nTrip notes from the filmmaker (use them for location_guess when they fit what you see):\n{notes}\n" if notes else ""
    prompt = PROMPT.format(batch=bp, raw=RAW, notes=notes)
    r = subprocess.run(["claude", "-p", prompt, "--allowedTools", "Read", "Write",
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
