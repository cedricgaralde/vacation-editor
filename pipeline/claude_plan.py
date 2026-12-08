#!/usr/bin/env python3
"""Edit plan with Claude Code in headless mode (`claude -p`), from the text clip analysis only (no images),
then validate with check_plan.py and ask for fixes until it passes (max 3 rounds).

usage: claude_plan.py VISION OUT_PLAN.json [--length "4:00–5:00"]
Trip notes (optional) come from env VLOG_NOTES_TEXT.
"""
import collections, json, os, re, shutil, subprocess, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import vlog_style

ROOT = Path(os.environ["VLOG_RUN"])
HERE = Path(__file__).parent
vision, out = sys.argv[1], Path(sys.argv[2]).resolve()
args = sys.argv[3:]

clips = json.loads((ROOT / "analysis" / f"clip_analysis_{vision}.json").read_text())
usable = [c for c in clips if not c["preprocessing"]["exclude"]]
total_min = sum(c["duration"] for c in usable) / 60

# --- length: 4–5 min for a big trip, shorter for little footage ---
if "--length" in args:
    length = args[args.index("--length") + 1]
else:
    hi = max(1.0, min(5.0, total_min * 0.3))
    lo = hi * 0.8
    fmt = lambda m: f"{int(m)}:{int(round(m % 1 * 60)):02d}"
    length = f"{fmt(lo)}–{fmt(hi)}"
hi_min = float(length.split("–")[-1].split(":")[0]) + float(length.split("–")[-1].split(":")[1]) / 60
sections = "8–12" if hi_min >= 4 else "5–8" if hi_min >= 2.5 else "3–5"

# --- context from the footage itself ---
inv = json.loads((ROOT / "analysis" / "inventory.json").read_text())
cams = collections.Counter()
for m in inv[:: max(1, len(inv) // 6)]:     # a few files are enough
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format_tags=encoder,com.apple.quicktime.model",
                        "-of", "default=nw=1:nk=1", str(Path(os.environ["VLOG_FOOTAGE"]) / m["filename"])],
                       capture_output=True, text=True)
    cams[(r.stdout.strip().splitlines() or [""])[0]] += 1
cams = [c for c, _ in cams.most_common(2) if c]
dates = sorted((c.get("creation_time") or "")[:10] for c in usable if c.get("creation_time"))
langs = collections.Counter()
for d in (ROOT / "analysis" / "raw").iterdir():
    t = d / "transcript.json"
    if t.exists():
        j = json.loads(t.read_text())
        if j.get("segments"):
            langs[j.get("language", "?")] += 1
lang_s = ", ".join(f"{l} ({n} clips)" for l, n in langs.most_common(3)) or "little speech"
ctx = (f"a trip filmed on {' / '.join(cams) or 'unknown camera'}"
       + (f" between {dates[0]} and {dates[-1]}" if dates else "")
       + f". {len(usable)} usable clips, {total_min:.0f} min of footage. Detected speech languages: {lang_s}; "
         "the Whisper transcripts are rough. Infer the trip's days and places from the dates and visual descriptions. "
         "Camera clocks can be off: use clock times only for ordering clips, and the frame descriptions for day/night.")
notes = os.environ.get("VLOG_NOTES_TEXT", "").strip()
if notes:
    ctx += ("\n\nTrip notes from the filmmaker — these are facts; they override guesses in the clip analysis "
            "(e.g. place names):\n" + notes)

style = vlog_style.load()
mont = style["montage"]
if style["chapter_cards"]:
    section_text = ("— it is shown on screen as a chapter card when the section starts, so keep it short (title ≤ 28 "
                    "characters, subtitle ≤ 40). Name a place only if the trip notes name it or it is certain; otherwise "
                    "name the theme (e.g. \"Into the Wild — Bamboo trails\"). The montage has no chapter card.")
else:
    section_text = "(used for review; the video itself has no on-screen text)."
extra_rules, extra_fields, k = [], "", 8
if style["shot_order"]:
    extra_rules.append(f"{k}. **Shot order:** within each section, open wide (an establishing shot), then medium, then tight "
                       "details — use the keyframe shot types. Give every cut a `role`: `establish` (a wide shot that sets "
                       "the scene), `a-roll` (its speech carries it) or `b-roll`.")
    extra_fields += ', "role": "establish|a-roll|b-roll"'; k += 1
if style["speed_ramps"]:
    extra_rules.append(f"{k}. **Speed ramps:** for movement between places (driving, walking down stairs, a drone moving "
                       "forward) you may mark a cut `\"transition\": \"speed_ramp\"`, at most one per section, never in the "
                       "montage. Its start/end cover the whole movement in the source: 5–12 s of continuous camera movement "
                       "with no hard skip zone. It plays sped up (up to 4×) in about 3 s, with its natural sound muted. "
                       "Every other cut is `\"transition\": \"cut\"` (sound bridges between cuts are added automatically).")
    extra_fields += ', "transition": "cut|speed_ramp"'; k += 1
if style["lower_thirds"]:
    extra_rules.append(f"{k}. **Place label:** at most one cut per section may carry `\"lower_third\": \"Place name\"`, a small "
                       "on-screen label naming a specific spot inside the section (e.g. section \"Baguio — Pines and cool "
                       "air\", label \"Camp John Hay\"). Use only names written in the trip notes; without trip notes, use "
                       "no labels. Never in the montage.")
    k += 1
extra_rules = "".join(r + "\n" for r in extra_rules)

prompt = ((HERE / "planner_prompt.md").read_text()
          .replace("{{STYLE_NAME}}", style["name"]).replace("{{STYLE_BRIEF}}", style["brief"])
          .replace("{{MONTAGE_COUNT}}", f"{mont['min']}–{mont['max']}").replace("{{MONTAGE_SHOT}}", mont["planner_range"])
          .replace("{{PACING}}", style["pacing"]).replace("{{SECTION_TEXT}}", section_text)
          .replace("{{EXTRA_RULES}}", extra_rules).replace("{{EXTRA_FIELDS}}", extra_fields)
          .replace("{{ANALYSIS_TXT}}", str(ROOT / "analysis" / f"plan_input_{vision}.txt"))
          .replace("{{PLAN_OUT}}", str(out)).replace("{{CONTEXT}}", ctx)
          .replace("{{LENGTH}}", length).replace("{{SECTIONS}}", sections))
(ROOT / "planner_prompt_filled.md").write_text(prompt)


def claude(p):
    r = subprocess.run([shutil.which("claude") or "claude", "-p", p, "--allowedTools", "Read", "Write", "Edit",
                        "--permission-mode", "acceptEdits", "--output-format", "text"],
                       cwd=ROOT, capture_output=True, text=True, timeout=3600)
    return r.stdout.strip()


def check():
    r = subprocess.run([sys.executable, "-I", "-X", "utf8", str(HERE / "check_plan.py"), str(out), vision],
                       capture_output=True, text=True, env=os.environ)
    return r.returncode, r.stdout + r.stderr


print(f"planning ({style['name']} style): target {length}, {sections} sections", flush=True)


# ---------- the Anthropic API route (the app): plan returned as JSON by schema, fixed in conversation ----------
CUT = {"type": "object", "additionalProperties": False,
       "required": ["file", "start", "end", "note", "subtitle", "audio", "role", "transition", "lower_third",
                    "fade_in", "fade_out"],
       "properties": {"file": {"type": "string"}, "start": {"type": "number"}, "end": {"type": "number"},
                      "note": {"type": "string"}, "subtitle": {"type": "string"},
                      "audio": {"type": "string", "enum": ["speech", "ambient", "montage"]},
                      "role": {"type": "string", "enum": ["establish", "a-roll", "b-roll", ""]},
                      "transition": {"type": "string", "enum": ["cut", "speed_ramp"]},
                      "lower_third": {"type": "string", "description": "place label, or empty"},
                      "fade_in": {"type": "number", "description": "0 = none"},
                      "fade_out": {"type": "number", "description": "0 = none"}}}
PLAN_SCHEMA = {"type": "object", "additionalProperties": False,
               "required": ["title", "structure", "bgm_suggestion", "editing_notes"],
               "properties": {"title": {"type": "string"},
                              "structure": {"type": "array", "items": {
                                  "type": "object", "additionalProperties": False,
                                  "required": ["section", "description", "montage", "clips"],
                                  "properties": {"section": {"type": "string"}, "description": {"type": "string"},
                                                 "montage": {"type": "boolean"},
                                                 "clips": {"type": "array", "items": CUT}}}},
                              "bgm_suggestion": {"type": "string"}, "editing_notes": {"type": "string"}}}


def tidy(plan):
    """drop the schema's 'none' placeholders so the plan reads like a hand-written one"""
    for sec in plan["structure"]:
        for c in sec["clips"]:
            for k, empty in (("lower_third", ""), ("role", ""), ("fade_in", 0), ("fade_out", 0)):
                if c.get(k) == empty:
                    c.pop(k)
            if c.get("transition") == "cut":
                c.pop("transition")
    return plan


def plan_with_api():
    import claude_api
    analysis_txt = ROOT / "analysis" / f"plan_input_{vision}.txt"
    p = prompt
    for old, new in ((f"Read the clip analysis at: `{analysis_txt}`", "The clip analysis is at the end of this message."),
                     (f"Write ONLY valid JSON to `{out}`, with this schema:", "Reply with ONLY the edit plan as JSON, in this schema:"),
                     ("Then write the file and reply with a 5-line summary: title, total duration, number of cuts, "
                      "average cut length, section list.", "Then reply with the JSON.")):
        assert old in p, f"planner prompt changed: {old[:40]}"
        p = p.replace(old, new)
    messages = [{"role": "user", "content": [
        {"type": "text", "text": p},
        {"type": "text", "text": "CLIP ANALYSIS\n\n" + analysis_txt.read_text(), "cache_control": {"type": "ephemeral"}}]}]
    plan, text = claude_api.call_json(claude_api.PLAN_MODEL, messages, PLAN_SCHEMA, max_tokens=64000, label="plan")
    out.write_text(json.dumps(tidy(plan), ensure_ascii=False, indent=2))
    for rnd in range(3):
        rc, rep = check()
        if rc == 0:
            print(rep); break
        print(f"fix round {rnd + 1}:\n{rep[-1200:]}", flush=True)
        messages += [{"role": "assistant", "content": text},
                     {"role": "user", "content": "This plan fails validation. Fix every error below (keep the brief's "
                      "length and pacing rules) and reply with the complete corrected plan as JSON. Validation output:"
                      f"\n\n{rep}"}]
        plan, text = claude_api.call_json(claude_api.PLAN_MODEL, messages, PLAN_SCHEMA, max_tokens=64000,
                                          label=f"plan fix {rnd + 1}")
        out.write_text(json.dumps(tidy(plan), ensure_ascii=False, indent=2))
    else:
        rc, rep = check()
        print(rep)
        if rc:
            sys.exit("plan still has errors after 3 fix rounds")
    out.with_suffix(".planner.json").write_text(out.read_text())
    print(f"Claude cost of this run so far: ${claude_api.spent(ROOT)}")
    sys.exit(0)


if os.environ.get("VLOG_CLAUDE") == "api":
    plan_with_api()
print(claude(prompt)[-1500:], flush=True)
for rnd in range(3):
    if not out.exists():
        print("plan file missing, asking again", flush=True)
        print(claude(prompt)[-800:], flush=True)
        continue
    try:
        json.loads(out.read_text())
    except Exception as e:
        rc, rep = 1, f"the file is not valid JSON: {e}"
    else:
        rc, rep = check()
    if rc == 0:
        print(rep)
        break
    print(f"fix round {rnd + 1}:\n{rep[-1200:]}", flush=True)
    claude(f"The edit plan at {out} fails validation. Fix every error below by editing that file "
           f"(keep the brief's length and pacing rules from {ROOT / 'planner_prompt_filled.md'}; "
           f"the clip analysis is {ROOT / 'analysis' / f'plan_input_{vision}.txt'}). Validation output:\n\n{rep}")
else:
    rc, rep = check()
    print(rep)
    if rc:
        sys.exit("plan still has errors after 3 fix rounds")

# the planner's own output, untouched: lets --replan tell whether a person has edited the edit plan since
out.with_suffix(".planner.json").write_text(out.read_text())
