"""Make one vlog: the eight pipeline steps, in order, for one Run.

Shared by the command line (make_vlog.py / make_vlog.sh) and the app's engine (engine.py), so the order of the
steps, the caching rules and the hand-edit protection live in one place. Each step is one of the stage scripts,
run as a child process; their output goes to the Run's log, and progress goes to progress.jsonl as JSON lines
({"type": "step" | "progress" | "log" | "state", ...}) for the app to show.

Every step is cached per clip inside the Run folder: running the same Run again resumes where it stopped.
The footage folder is only ever read.
"""
import datetime, filecmp, json, os, re, shutil, subprocess, sys, time
from dataclasses import dataclass, field, asdict
from pathlib import Path

PIPE = Path(__file__).resolve().parent
sys.path.insert(0, str(PIPE))
import clips as clipnames
import runtime, vlog_style

AUDIO = (".mp3", ".m4a", ".wav", ".flac")
STEPS = [("probe", "Reading the clips"), ("transcribe", "Transcribing speech"), ("vision", "Looking at the footage"),
         ("cleanup", "Cleaning up the analysis"), ("plan", "Planning the edit"),
         ("prepare", "Beat grid, style and colour"), ("render", "Rendering"), ("music", "Mixing the music")]


LOOKS = ("teal", "film", "clean")
CUSTOM_LUT = "custom_look.cube"     # inside the Run folder; kept when the analysis is deleted


def import_lut(src, run_dir):
    """check that ffmpeg can use a 3D LUT file, then copy it into the Run as its custom look, so the Run keeps
    working if the original moves. Raises ValueError with a plain message."""
    src = Path(src).expanduser()
    if not src.is_file():
        raise ValueError(f"LUT file not found: {src}")
    if src.suffix.lower() != ".cube":
        raise ValueError(f"{src.name} isn't a .cube LUT (only .cube 3D LUTs are supported)")
    head = src.read_text(encoding="utf-8", errors="replace")
    if not re.search(r"^\s*LUT_3D_SIZE\s+\d+", head, re.M):
        raise ValueError(f"{src.name} isn't a 3D LUT" + (" (it's a 1D LUT)" if "LUT_1D_SIZE" in head else "")
                         + ": only 3D .cube LUTs (with LUT_3D_SIZE) are supported")
    r = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=gray:s=16x16:d=0.04",
                        "-vf", f"format=gbrp16le,lut3d=file={runtime.filter_path(src)}", "-frames:v", "1",
                        "-f", "null", "-"], capture_output=True, text=True)
    if r.returncode:
        raise ValueError(f"{src.name} couldn't be read as a 3D LUT: the file looks damaged or isn't a standard .cube")
    Path(run_dir).mkdir(parents=True, exist_ok=True)
    dst = Path(run_dir) / CUSTOM_LUT
    if src.resolve() != dst.resolve():
        shutil.copyfile(src, dst)
    return dst


class StepFailed(Exception):
    def __init__(self, step, message, tail=""):
        super().__init__(message)
        self.step, self.tail = step, tail


@dataclass
class Options:
    style: str = vlog_style.DEFAULT
    look: str = ""                  # "" → the style's default; "none" → no look; "custom" → the Run's custom_look.cube
    lut: str = ""                   # a .cube file to import as the "custom" look (copied into the Run)
    beat: bool = True
    length: str = ""                # "3:00–4:00"; "" → automatic
    vision: str = "claude"          # claude | zai
    claude: str = "cli"             # cli (Claude Code login) | api (ANTHROPIC_API_KEY)
    chapter_cards: bool = False
    skip_vertical: bool = False
    notes: str = ""                 # Trip Notes text
    music: str = ""                 # path; "" → first audio file at the top of the footage folder
    encoder: str = "x264"           # x264 | nvenc
    review: bool = False            # stop after the edit plan
    replan: bool = False            # make a new edit plan (a hand-edited one is backed up first)
    review_pages: bool = True       # also build the HTML review pages if ai-video-editing-skill is present


class Progress:
    """writes progress.jsonl + the human log; `echo` also prints the human lines (command line)"""

    def __init__(self, run_dir, echo=True):
        self.jsonl = open(run_dir / "progress.jsonl", "a", encoding="utf-8")
        self.log = open(run_dir / "make_vlog.log", "a", encoding="utf-8")
        self.echo = echo

    def event(self, **e):
        e.setdefault("time", datetime.datetime.now().isoformat(timespec="seconds"))
        self.jsonl.write(json.dumps(e, ensure_ascii=False) + "\n"); self.jsonl.flush()

    def line(self, text):
        self.log.write(text + "\n"); self.log.flush()
        if self.echo:
            print(text, flush=True)

    def step(self, k):
        key, label = STEPS[k]
        self.line(f"\n━━ {k + 1}/{len(STEPS)} {label} ({datetime.datetime.now():%H:%M:%S})")
        self.event(type="step", index=k + 1, total=len(STEPS), key=key, label=label)


# progress inside a step, parsed from the stage scripts' own output
_COUNTERS = [(re.compile(r"^\[(\d+)/(\d+)\]"), None),                 # probe, transcribe
             (re.compile(r"^\s*cut (\d+)/(\d+)"), "render"),
             (re.compile(r"^\s*batch (\d+): (\d+)/(\d+) clips described"), "vision")]


def _env(run_dir, footage, o):
    env = dict(os.environ)
    env.update(VLOG_RUN=str(run_dir), VLOG_FOOTAGE=str(footage), VLOG_VISION=o.vision, VLOG_STYLE=o.style,
               VLOG_CHAPTER_CARDS="1" if o.chapter_cards else "0", VLOG_SKIP_VERTICAL="1" if o.skip_vertical else "0",
               VLOG_NOTES_TEXT=o.notes, VLOG_CLAUDE=o.claude, VLOG_ENCODER=o.encoder)
    return env


class Runner:
    def __init__(self, run_dir, footage, o, progress):
        self.run, self.footage, self.o, self.p = run_dir, footage, o, progress
        self.env = _env(run_dir, footage, o)
        self.key = "setup"
        self.batches = 0

    def py(self, script, *args, quiet=False, capture=False):
        """run one stage script; stream its output to the log; raise StepFailed on error"""
        cmd = [sys.executable, "-I", "-X", "utf8", str(PIPE / script), *map(str, args)]
        proc = subprocess.Popen(cmd, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                encoding="utf-8", errors="replace", bufsize=1)
        out = []
        for raw in proc.stdout:
            line = raw.rstrip("\n")
            out.append(line)
            for rx, only in _COUNTERS:
                m = rx.match(line)
                if m and (only is None or only == self.key):
                    if only == "vision":
                        self.batches += 1
                        self.p.event(type="progress", key=self.key, done=self.batches, total=self._vision_total())
                    else:
                        self.p.event(type="progress", key=self.key, done=int(m[1]), total=int(m[2]))
            if not quiet and not (line.startswith("[") and ": cached" in line):
                self.p.line(line)
        if proc.wait():
            tail = "\n".join(out[-25:])
            if quiet:
                self.p.line(tail)
            raise StepFailed(self.key, f"{script} failed (exit {proc.returncode})", tail)
        return "\n".join(out) if capture else None

    def _vision_total(self):
        try:
            jobs = json.loads((self.run / "analysis" / "claude_vision_jobs.json").read_text())
            return max(1, -(-len(jobs) // 15))
        except Exception:
            return 0

    def step(self, k):
        self.key = STEPS[k][0]
        self.p.step(k)


def _replan_backup(run, p):
    plan = run / "edit_plan.json"
    if not plan.exists() or plan.stat().st_size == 0:
        return
    planner = run / "edit_plan.planner.json"
    if not (planner.exists() and filecmp.cmp(plan, planner, shallow=False)):   # a person changed it: keep it
        hand = run / "edit_plan.hand.json"
        if hand.exists():
            hand = run / f"edit_plan.hand-{datetime.datetime.now():%Y%m%d-%H%M%S}.json"
        shutil.copy2(plan, hand)
        p.line(f"edit plan was changed by hand: saved as {hand}")
    for f in [plan, planner, run / "edit_plan.footage.json", *run.glob("edit_plan_*.json")]:
        f.unlink(missing_ok=True)


def find_music(footage):
    return next((str(f) for f in sorted(Path(footage).iterdir()) if f.is_file() and f.suffix.lower() in AUDIO), "")


def check_tools(o):
    """problems that stop a Run before it starts, in plain words"""
    problems = []
    for t in ("ffmpeg", "ffprobe"):
        if not shutil.which(t):
            problems.append(f"{t} is not installed")
    # planning always uses Claude (vision too, unless it is z.ai)
    if o.claude == "cli" and not shutil.which("claude"):
        problems.append("Claude Code (the 'claude' command) is not installed or not on PATH")
    if o.claude == "api" and not os.environ.get("ANTHROPIC_API_KEY"):
        problems.append("no Anthropic API key")
    if o.style not in vlog_style.names():
        problems.append(f"unknown style '{o.style}' (have: {', '.join(vlog_style.names())})")
    if o.look not in ("", "none", "custom", *LOOKS):
        problems.append(f"unknown look '{o.look}'")
    return problems


def run(run_dir, footage, o, echo=True):
    """make (or resume) the vlog of one Run. Returns {"state": "review" | "done", ...}; raises StepFailed."""
    runtime.prepare_env()                            # bundled ffmpeg, CUDA libraries, Whisper model
    run_dir, footage = Path(run_dir), Path(footage).resolve()
    (run_dir / "analysis" / "raw").mkdir(parents=True, exist_ok=True)
    (run_dir / "output").mkdir(exist_ok=True)
    p = Progress(run_dir, echo)
    r = Runner(run_dir, footage, o, p)
    try:
        return _run(r, run_dir, footage, o, p)
    except StepFailed as e:
        p.event(type="state", state="failed", step=e.step, message=str(e), tail=e.tail)
        raise


def _run(r, run_dir, footage, o, p):
    problems = check_tools(o)
    if problems:
        raise StepFailed("setup", "; ".join(problems))
    if o.lut:
        if o.look not in ("", "custom"):
            raise StepFailed("setup", f"choose either a custom LUT or the '{o.look}' look, not both")
        try:
            import_lut(o.lut, run_dir)
        except ValueError as e:
            raise StepFailed("setup", str(e))
    look = "custom" if o.lut else (o.look or vlog_style.load(o.style)["default_look"])
    if look == "custom" and not (run_dir / CUSTOM_LUT).exists():
        raise StepFailed("setup", "this vlog's custom LUT is missing: start a new vlog with the LUT file")
    n_clips = len(clipnames.find(footage))
    if not n_clips:
        raise StepFailed("setup", f"no .mp4/.mov clips in {footage}")
    music = o.music or find_music(footage)
    beat = o.beat and bool(music)
    p.event(type="state", state="running")
    p.line(f"run: {run_dir}")
    p.line(f"footage: {n_clips} clips | style: {o.style}{' + chapter cards' if o.chapter_cards else ''} | "
           f"music: {music or 'none'} | look: {look} | beat cut: {'yes' if beat else 'no'} | vision: {o.vision}")

    # ---------- analysis ----------
    r.step(0); r.py("stage1_probe.py")
    r.step(1); r.py("stage3_transcribe.py")
    r.step(2)
    if o.vision == "claude":
        r.py("contact_sheets.py"); r.py("claude_vision.py")
    else:
        key = Path.home() / ".config" / "zai_api_key"
        if not key.exists():
            raise StepFailed("vision", "z.ai key missing: put it in ~/.config/zai_api_key")
        r.env["ZAI_API_KEY"] = key.read_text().strip()
        for _ in range(60):
            r.py("stage3_vision.py")
            left = _zai_left(run_dir, o)
            if not left:
                break
            p.line(f"z.ai: {left} clips left (free tier is often overloaded), retrying in 60 s"); time.sleep(60)
    r.step(3)
    r.py("stage35_preprocess.py", "--vision", o.vision)
    r.py("export_plan_input.py", o.vision)

    # ---------- plan ----------
    plan = run_dir / "edit_plan.json"
    if o.replan:
        _replan_backup(run_dir, p)
    r.step(4)
    if plan.exists() and plan.stat().st_size:
        p.line(f"using existing {plan} (replan to make a new one)")
        r.py("plan_footage.py", "check", plan)                       # a clip it uses was removed → stop
        try:
            out = r.py("check_plan.py", plan, o.vision, quiet=True, capture=True)
        except StepFailed as e:
            raise StepFailed("plan", "the edit plan has errors: fix them or replan", e.tail)
        p.line("\n".join(out.splitlines()[:4]))
    else:
        r.py("claude_plan.py", o.vision, plan, *(["--length", o.length] if o.length else []))
        r.py("plan_footage.py", "record", plan)
    rev = run_dir / "output" / "review"
    rev.mkdir(parents=True, exist_ok=True)
    summary = r.py("apply_style.py", plan, rev / "plan_review.json", "--review", quiet=True, capture=True)
    p.line(summary.splitlines()[-1] if summary else "")
    if o.review_pages:
        _review_pages(r, run_dir, footage, rev, o)
    if o.review:
        p.event(type="state", state="review", plan=str(plan), review=str(rev / "plan_review.json"))
        p.line(f"\nStopped for review: {plan}")
        return {"state": "review", "plan": str(plan)}

    # ---------- render plan ----------
    r.step(5)
    r.py("render.py", plan, "--fix-only")                              # → edit_plan_fixed.json
    fixed = run_dir / "edit_plan_fixed.json"
    if beat:
        bpm, first, score = r.py("mix_bgm.py", "--detect", music, quiet=True, capture=True).split()[-3:]
        p.line(f"music: {bpm} BPM, first beat at {first}s (fit {score})")
        rplan = run_dir / "edit_plan_beat.json"
        r.py("build_beat_plan.py", fixed, rplan, "--beat", 60 / float(bpm))
        mixopt = ["--bpm", bpm, "--offset", first]
    else:
        d = json.loads(fixed.read_text()); d["speech_fixed"] = True
        rplan = run_dir / "edit_plan_render.json"
        rplan.write_text(json.dumps(d, ensure_ascii=False, indent=2))
        mixopt = ["--bpm", "auto", "--offset", "0"]
    styled = rplan.with_name(rplan.stem + "_styled.json")
    r.py("apply_style.py", rplan, styled)
    rplan = styled
    if look != "none":
        graded = rplan.with_name(rplan.stem + "_graded.json")
        r.py("make_graded_plan.py", rplan, graded, look)
        rplan = graded

    # ---------- render + music ----------
    r.step(6)
    r.py("render.py", rplan, "--out", "final_nobgm.mp4")
    r.step(7)
    out = run_dir / "output"
    final = out / "final.mp4"
    if music:
        r.py("mix_bgm.py", rplan.with_name(rplan.stem + "_fixed.json"), out / "final_nobgm.mp4", music, final, *mixopt)
    else:
        shutil.copy2(out / "final_nobgm.mp4", final); p.line("no music file → final.mp4 has the natural sound only")
    lut = run_dir / CUSTOM_LUT if look == "custom" else run_dir / "luts" / f"{look}.cube"
    if look != "none" and lut.exists():
        shutil.copy2(lut, out / f"look_{look}.cube")
    shutil.rmtree(out / "build", ignore_errors=True)        # per-cut pieces, not needed once final.mp4 is verified
    info = media_info(final)
    p.line(f"\n✔ {final}\n  video {info['video_s']:.2f}s, audio {info['audio_s']:.2f}s, "
           f"I: {info['lufs']} LUFS  Peak: {info['peak']} dBFS  size {info['size_mb']:.0f} MB")
    p.event(type="state", state="done", output=str(final), **info)
    return {"state": "done", "output": str(final), **info}


def _zai_left(run_dir, o):
    n = 0
    for mp in (run_dir / "analysis" / "raw").glob("*/meta.json"):
        m = json.loads(mp.read_text())
        if m.get("frames") and m["duration"] >= 1.5 and (m.get("orientation") != "portrait" or not o.skip_vertical) \
                and not (mp.parent / "vision.json").exists():
            n += 1
    return n


def _review_pages(r, run_dir, footage, rev, o):
    """the HTML dashboard + storyboard from ai-video-editing-skill, if it is checked out (command line only)"""
    skill = PIPE.parent / "ai-video-editing-skill" / "scripts"
    if not (skill / "gen_dashboard.py").exists():
        return
    py = [sys.executable, "-I", "-X", "utf8"]
    tmp = rev / "dashboard_tmp"
    ok = subprocess.run(py + [str(skill / "gen_dashboard.py"), "--analysis", str(run_dir / "analysis" / f"clip_analysis_{o.vision}.json"),
                              "--plan", str(rev / "plan_review.json"), "--footage", str(footage), "--out", str(tmp)],
                        env=r.env, capture_output=True).returncode == 0
    if ok:
        shutil.rmtree(rev / "thumbnails", ignore_errors=True)
        if (tmp / "thumbnails").exists():
            shutil.move(str(tmp / "thumbnails"), str(rev / "thumbnails"))
        shutil.move(str(tmp / "dashboard.html"), str(rev / "dashboard.html"))
        shutil.rmtree(tmp, ignore_errors=True)
    subprocess.run(py + [str(skill / "gen_storyboard.py"), "--plan", str(rev / "plan_review.json"), "--footage", str(footage),
                         "--out", str(rev / "storyboard")], env=r.env, capture_output=True)
    if (rev / "dashboard.html").exists() and (rev / "storyboard" / "index.html").exists():
        subprocess.run(py + [str(PIPE / "translate_review.py"), str(rev)], env=r.env, capture_output=True)
        r.p.line(f"review pages: {rev / 'dashboard.html'}, {rev / 'storyboard' / 'index.html'}")


def media_info(f):
    def dur(stream):
        out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", stream, "-show_entries", "stream=duration",
                              "-of", "csv=p=0", str(f)], capture_output=True, text=True).stdout.strip()
        return float(out or 0)
    lu = subprocess.run(["ffmpeg", "-nostats", "-i", str(f), "-vn", "-af", "ebur128=peak=true", "-f", "null", "-"],
                        capture_output=True, text=True).stderr
    i = re.findall(r"^\s+I:\s+(-?[\d.]+) LUFS", lu, re.M)
    pk = re.findall(r"^\s+Peak:\s+(-?[\d.]+) dBFS", lu, re.M)
    return {"video_s": dur("v:0"), "audio_s": dur("a:0"), "lufs": float(i[-1]) if i else None,
            "peak": float(pk[-1]) if pk else None, "size_mb": f.stat().st_size / 1e6}
