#!/usr/bin/env python3
"""Vacation Editor's engine: everything the app's UI asks for, answered as JSON on stdout.

The UI (Godot) never touches files, keys or processes itself: it runs `engine.py <command>` and reads the JSON.
State lives in the app's private data folder (trips/, runs/, settings.json); finished vlogs are copied to the
user's Videos folder. Runs wait in a queue and are made one at a time by a background worker, which starts by
itself when something is queued and exits when the queue is empty.

  engine.py info
  engine.py key status | key set (key on stdin or in VACATION_EDITOR_KEY_IN) | key delete
  engine.py settings [--claude auto|api|cli] [--encoder nvenc|x264] [--videos DIR]
                     [--vision-model M] [--plan-model M] [--privacy-seen]
  engine.py estimate --trip ID [--run ID]         (rough Claude cost before starting)
  engine.py trips list
  engine.py trips add --folder DIR [--name N] [--notes TEXT] [--music FILE]
  engine.py trips update ID [--name N] [--notes TEXT] [--music FILE]
  engine.py trips locate ID --folder DIR          (the footage folder moved)
  engine.py trips delete-analysis ID              (transcripts, plans, caches; keeps finished vlogs)
  engine.py trips remove ID
  engine.py runs list [--trip ID]
  engine.py runs create --trip ID [--style S] [--look L | --lut FILE.cube] [--length "3:00–4:00"] [--no-beat]
                        [--chapter-cards] [--skip-vertical] [--no-review] [--name N]
  engine.py runs show ID
  engine.py runs review ID                        (the edit plan with thumbnails, for the review screen)
  engine.py runs render ID | replan ID | retry ID | cancel ID | remove ID
  engine.py runs watch ID                         (streams progress as JSON lines until the Run stops)
  engine.py setup status | start | cancel         (first launch: GPU check, download CUDA libraries + Whisper)
  engine.py worker                                (the queue; started automatically)
"""
import argparse, datetime, json, os, re, secrets, shutil, signal, subprocess, sys, time
from pathlib import Path

PIPE = Path(__file__).resolve().parent
sys.path.insert(0, str(PIPE))
import clips as clipnames
import app_setup, claude_api, orchestrate, runtime, vlog_style

APP = "Vacation Editor"
KEYRING_SERVICE, KEYRING_USER = "vacation-editor", "anthropic-api-key"
TERMINAL = {"review", "done", "failed", "cancelled"}


# ---------- where things live ----------
def data_dir():
    return runtime.data_dir()


def default_videos_dir():
    base = None
    if sys.platform != "win32" and shutil.which("xdg-user-dir"):
        out = subprocess.run(["xdg-user-dir", "VIDEOS"], capture_output=True, text=True).stdout.strip()
        if out and out != str(Path.home()):
            base = Path(out)
    return (base or Path.home() / "Videos") / "Vacation Edit"


def settings():
    f = data_dir() / "settings.json"
    s = {"claude": "auto", "encoder": "nvenc", "videos": str(default_videos_dir()),
         "vision_model": "claude-sonnet-5-5", "plan_model": "claude-opus-5-5", "privacy_seen": False}
    if f.exists():
        s.update(json.loads(f.read_text()))
    return s


def encoder(s):
    """the app's own ffmpeg is an LGPL build: it encodes with NVENC only (x264 is GPL)"""
    return "nvenc" if runtime.bundled_ffmpeg() else s["encoder"]


def save_settings(s):
    (data_dir() / "settings.json").write_text(json.dumps(s, indent=1))


def _read(p):
    return json.loads(Path(p).read_text())


def _write(p, d):
    tmp = Path(str(p) + ".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1))
    tmp.replace(p)                                   # atomic: the UI never reads half a file


def _now():
    return datetime.datetime.now().isoformat(timespec="seconds")


def _slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "trip"


class Fail(Exception):
    pass


# ---------- Claude key ----------
def get_key():
    import keyring
    try:
        return keyring.get_password(KEYRING_SERVICE, KEYRING_USER)
    except Exception:
        return None


def claude_mode(s=None):
    """which Claude connection a Run uses: the user's choice, or (auto) the API key if set, else Claude Code"""
    s = s or settings()
    if s["claude"] in ("api", "cli"):
        return s["claude"]
    return "api" if get_key() else "cli"


# ---------- Trips ----------
def trips_dir():
    d = data_dir() / "trips"; d.mkdir(exist_ok=True); return d


def scan(folder):
    """{clip name: size} for every video under the folder"""
    folder = Path(folder)
    return {clipnames.name(f, folder): f.stat().st_size for f in clipnames.find(folder)}


def trip_status(t):
    """ok | changed (clips added/removed) | missing (folder gone or holds other clips)"""
    folder = Path(t["folder"])
    if not folder.is_dir():
        return {"status": "missing", "added": 0, "removed": len(t["clips"])}
    now = scan(folder)
    added = sorted(set(now) - set(t["clips"]))
    removed = sorted(set(t["clips"]) - set(now))
    if t["clips"] and len(removed) > 0.5 * len(t["clips"]):
        return {"status": "missing", "added": len(added), "removed": len(removed)}
    return {"status": "changed" if added or removed else "ok", "added": len(added), "removed": len(removed)}


def load_trip(tid):
    f = trips_dir() / tid / "trip.json"
    if not f.exists():
        raise Fail(f"no trip '{tid}'")
    return _read(f)


def trip_summary(t):
    st = trip_status(t)
    runs = [r for r in all_runs() if r["trip"] == t["id"]]
    return {**{k: v for k, v in t.items() if k != "clips"}, "clip_count": len(t["clips"]),
            "size_gb": round(sum(t["clips"].values()) / 1e9, 1), **st, "runs": len(runs)}


def trips_add(a):
    folder = Path(a.folder).expanduser().resolve()
    if not folder.is_dir():
        raise Fail(f"{folder} is not a folder")
    found = scan(folder)
    if not found:
        raise Fail(f"no .mp4/.mov clips in {folder}")
    for t in (load_trip(p.name) for p in trips_dir().iterdir() if (p / "trip.json").exists()):
        if set(t["clips"]) == set(found):
            raise Fail(f"these clips are already the trip \"{t['name']}\"")
    name = a.name or folder.name
    tid = f"{_slug(name)}-{secrets.token_hex(2)}"
    t = {"id": tid, "name": name, "folder": str(folder), "notes": a.notes or "",
         "music": a.music or orchestrate.find_music(folder), "clips": found, "created": _now()}
    (trips_dir() / tid).mkdir()
    _write(trips_dir() / tid / "trip.json", t)
    return trip_summary(t)


def trips_update(a):
    t = load_trip(a.id)
    for k in ("name", "notes", "music"):
        v = getattr(a, k)
        if v is not None:
            t[k] = v
    t["clips"] = scan(t["folder"]) if Path(t["folder"]).is_dir() else t["clips"]   # accept added/removed clips
    _write(trips_dir() / a.id / "trip.json", t)
    return trip_summary(t)


def trips_locate(a):
    """the footage folder moved: accept a new one if it holds (most of) the same clips"""
    t = load_trip(a.id)
    folder = Path(a.folder).expanduser().resolve()
    now = scan(folder)
    same = len(set(now) & set(t["clips"]))
    if same < 0.5 * len(t["clips"]):
        raise Fail(f"{folder} holds {same} of this trip's {len(t['clips'])} clips — is it the right folder?")
    t["folder"] = str(folder)
    _write(trips_dir() / a.id / "trip.json", t)
    return trip_summary(t)


def trips_delete_analysis(a):
    t = load_trip(a.id)
    n = 0
    for r in all_runs():
        if r["trip"] == t["id"]:
            if r["state"] == "running":
                raise Fail("a run of this trip is being made: cancel it first")
            d = runs_dir() / r["id"]
            for p in d.iterdir():
                if p.name not in ("run.json", orchestrate.CUSTOM_LUT):     # the custom look isn't analysis
                    shutil.rmtree(p) if p.is_dir() else p.unlink()
            r["analysis_deleted"] = True
            _write(d / "run.json", r); n += 1
    return {"trip": t["id"], "runs_cleared": n}


def trips_remove(a):
    t = load_trip(a.id)
    for r in all_runs():
        if r["trip"] == t["id"]:
            if r["state"] == "running":
                raise Fail("a run of this trip is being made: cancel it first")
            shutil.rmtree(runs_dir() / r["id"])
    shutil.rmtree(trips_dir() / t["id"])
    return {"removed": t["id"]}


# ---------- Runs ----------
def runs_dir():
    d = data_dir() / "runs"; d.mkdir(exist_ok=True); return d


def all_runs():
    out = []
    for p in runs_dir().iterdir():
        if (p / "run.json").exists():
            out.append(_read(p / "run.json"))
    return sorted(out, key=lambda r: r["created"])


def load_run(rid):
    f = runs_dir() / rid / "run.json"
    if not f.exists():
        raise Fail(f"no run '{rid}'")
    return _read(f)


def save_run(r):
    _write(runs_dir() / r["id"] / "run.json", r)


def last_progress(rid, n=1):
    f = runs_dir() / rid / "progress.jsonl"
    if not f.exists():
        return []
    return [json.loads(l) for l in f.read_text(encoding="utf-8").splitlines()[-n:] if l.strip()]


def run_summary(r):
    s = dict(r)
    steps = [e for e in last_progress(r["id"], 200) if e["type"] in ("step", "progress")]
    s["step"] = next((e for e in reversed(steps) if e["type"] == "step"), None)
    s["progress"] = next((e for e in reversed(steps) if e["type"] == "progress"), None)
    s["claude_usd"] = claude_api.spent(runs_dir() / r["id"])     # actual, API route only
    s["queue_position"] = ([q["id"] for q in all_runs() if q["state"] == "queued"].index(r["id"]) + 1
                           if r["state"] == "queued" else None)
    return s


def _ready_to_make():
    """a Run needs the GPU and Setup's downloads: say plainly what's missing"""
    g = app_setup.gpu()
    if not g["ok"]:
        raise Fail(g["message"])
    if not (app_setup.cuda_ready() and app_setup.whisper_ready()):
        raise Fail("Setup isn't finished: the CUDA libraries and the Whisper model still need downloading")


def runs_create(a):
    t = load_trip(a.trip)
    _ready_to_make()
    if trip_status(t)["status"] == "missing":
        raise Fail(f"the footage of \"{t['name']}\" isn't at {t['folder']} any more: locate the folder first")
    style = a.style or vlog_style.DEFAULT
    if style not in vlog_style.names():
        raise Fail(f"unknown style '{style}'")
    look = a.look or ""
    if look not in ("", "none", "custom", *orchestrate.LOOKS):
        raise Fail(f"unknown look '{look}'")
    if a.lut and look not in ("", "custom"):
        raise Fail(f"choose either a custom LUT or the '{look}' look, not both")
    if look == "custom" and not a.lut:
        raise Fail("the custom look needs a LUT file (--lut)")
    n = sum(1 for r in all_runs() if r["trip"] == t["id"]) + 1
    rid = f"{t['id']}-{n:02d}-{secrets.token_hex(2)}"
    if a.lut:                                        # copied into the Run now, so moving the original later is fine
        look = "custom"
        (runs_dir() / rid).mkdir()
        try:
            orchestrate.import_lut(a.lut, runs_dir() / rid)
        except ValueError as err:
            shutil.rmtree(runs_dir() / rid)
            raise Fail(str(err))
    r = {"id": rid, "trip": t["id"], "name": a.name or f"{t['name']} — {style} {n}", "created": _now(),
         "state": "queued", "queued": _now(),
         "options": {"style": style, "look": look, "lut_name": Path(a.lut).name if a.lut else "", "length": a.length or "", "beat": not a.no_beat,
                     "chapter_cards": a.chapter_cards, "skip_vertical": a.skip_vertical,
                     "review": not a.no_review, "replan": False}}
    (runs_dir() / rid).mkdir(exist_ok=True)
    save_run(r)
    ensure_worker()
    return run_summary(r)


def _requeue(r, **opts):
    if r["state"] in ("queued", "running"):
        raise Fail(f"run is already {r['state']}")
    r["options"].update(opts)
    r.update(state="queued", queued=_now(), message="")
    r.pop("analysis_deleted", None)
    save_run(r)
    ensure_worker()
    return run_summary(r)


def runs_render(a):
    r = load_run(a.id)
    return _requeue(r, review=False)


def runs_replan(a):
    r = load_run(a.id)
    return _requeue(r, review=True, replan=True)


def runs_retry(a):
    """run a failed or cancelled Run again with the same options (cached steps are kept)"""
    r = load_run(a.id)
    if r["state"] not in ("failed", "cancelled"):
        raise Fail(f"run is {r['state']}: only failed or cancelled runs can be retried")
    _ready_to_make()
    return _requeue(r)


def runs_cancel(a):
    r = load_run(a.id)
    if r["state"] == "queued":
        r.update(state="cancelled", finished=_now()); save_run(r)
    elif r["state"] == "running":
        r["cancel"] = True; save_run(r)               # the worker stops it
        pid = r.get("pid")
        if pid:
            _kill_tree(pid)
    else:
        raise Fail(f"run is {r['state']}, nothing to cancel")
    return run_summary(load_run(a.id))


def runs_remove(a):
    r = load_run(a.id)
    if r["state"] == "running":
        raise Fail("cancel the run first")
    shutil.rmtree(runs_dir() / r["id"])
    return {"removed": r["id"]}


def runs_review(a):
    """the edit plan as the review screen shows it: sections and cuts with thumbnails, timing, sound and text.
    Timing is the plan's own; the beat grid moves cut edges by a fraction of a second when rendering."""
    import hashlib
    from concurrent.futures import ThreadPoolExecutor
    r = load_run(a.id)
    t = load_trip(r["trip"])
    rd = runs_dir() / r["id"]
    plan = rd / "edit_plan.json"
    if not plan.exists():
        raise Fail("this run has no edit plan yet")
    o = r["options"]
    rev = rd / "output" / "review"
    (rev / "thumbs").mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, VLOG_RUN=str(rd), VLOG_FOOTAGE=t["folder"], VLOG_VISION="claude", VLOG_STYLE=o["style"],
               VLOG_CHAPTER_CARDS="1" if o["chapter_cards"] else "0", VLOG_NOTES_TEXT=t["notes"])
    styled = rev / "plan_styled.json"
    p = subprocess.run([sys.executable, "-I", "-X", "utf8", str(PIPE / "apply_style.py"), str(plan), str(styled)],
                       env=env, capture_output=True, text=True)
    if p.returncode:
        raise Fail("couldn't prepare the review: " + (p.stderr or p.stdout)[-400:])
    d = _read(styled)
    ana_f = rd / "analysis" / "clip_analysis_claude.json"
    vertical = {c["filename"] for c in _read(ana_f) if c.get("orientation") == "portrait"} if ana_f.exists() else set()

    def thumb(c):
        """a 320×180 frame from the middle of the cut (vertical clips padded), cached by file and time"""
        mid = (float(c["start"]) + float(c["end"])) / 2
        key = hashlib.sha1(f"{c['file']}@{mid:.2f}".encode()).hexdigest()[:16]
        out = rev / "thumbs" / f"{key}.jpg"
        if not out.exists():
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{mid:.2f}", "-i", str(Path(t["folder"]) / c["file"]),
                            "-frames:v", "1", "-vf", "scale=320:180:force_original_aspect_ratio=decrease,"
                            "pad=320:180:(ow-iw)/2:(oh-ih)/2:color=0x1b1e24", "-q:v", "4", str(out)], capture_output=True)
        return str(out) if out.exists() else ""

    cuts = [c for sec in d["structure"] for c in sec["clips"]]
    with ThreadPoolExecutor(6) as ex:
        thumbs = list(ex.map(thumb, cuts))
    sections, n, total = [], 0, 0.0
    for sec in d["structure"]:
        items, dur = [], 0.0
        for k, c in enumerate(sec["clips"]):
            seconds = vlog_style.timeline_seconds(c)
            first = k == 0
            items.append({
                "n": n + 1, "file": c["file"], "start": round(float(c["start"]), 2), "end": round(float(c["end"]), 2),
                "seconds": round(seconds, 2), "note": c.get("note", ""), "speech": c.get("subtitle", "") if c.get("audio") == "speech" else "",
                "audio": c.get("audio", "ambient"), "role": c.get("role", ""), "vertical": c["file"] in vertical,
                "ramp": bool(c.get("ramp")), "ramp_source": round(float(c["end"]) - float(c["start"]), 1) if c.get("ramp") else 0,
                "j_lead": c.get("audio_lead", 0), "l_trail": c.get("audio_trail", 0),
                "lower_third": c.get("lower_third", ""), "chapter_card": sec["section"] if first and sec.get("chapter_card") else "",
                "thumb": thumbs[n]})
            dur += seconds; n += 1
        sections.append({"name": sec["section"], "montage": bool(sec.get("montage")), "chapter_card": bool(sec.get("chapter_card")),
                         "seconds": round(dur, 1), "cuts": items})
        total += dur
    body = [c["seconds"] for s_ in sections if not s_["montage"] for c in s_["cuts"]]
    return {"run": r["id"], "state": r["state"], "title": d.get("title", ""), "notes": d.get("editing_notes", ""),
            "style": o["style"], "seconds": round(total, 1), "cuts": n, "sections": sections,
            "avg_cut": round(sum(body) / len(body), 2) if body else 0}


def runs_watch(a):
    """stream progress.jsonl as it grows; stop once the Run is no longer queued/running"""
    f = runs_dir() / a.id / "progress.jsonl"
    pos = 0
    while True:
        if f.exists():
            with open(f, encoding="utf-8") as fh:
                fh.seek(pos)
                for line in fh:
                    if line.endswith("\n"):
                        sys.stdout.write(line); pos += len(line.encode("utf-8"))
                sys.stdout.flush()
        r = load_run(a.id)
        if r["state"] not in ("queued", "running"):
            print(json.dumps({"type": "run", **run_summary(r)}, ensure_ascii=False), flush=True)
            return None
        time.sleep(0.5)


# ---------- the queue ----------
def _lock(path):
    """an exclusive, non-blocking lock held for the process's lifetime; None if someone else holds it"""
    fh = open(path, "a+")
    try:
        if sys.platform == "win32":
            import msvcrt
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return fh
    except OSError:
        fh.close()
        return None


def _detached(cmd, log):
    kw = {"stdin": subprocess.DEVNULL, "stdout": log, "stderr": subprocess.STDOUT}
    if sys.platform == "win32":
        # its own process group, with a hidden console: ffmpeg & co. inherit it instead of each opening a window
        kw["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
    else:
        kw["start_new_session"] = True
    return subprocess.Popen(cmd, **kw)


def ensure_worker():
    if os.environ.get("VACATION_EDITOR_NO_WORKER") == "1":     # tests: start the worker by hand
        return
    probe = _lock(data_dir() / "worker.lock")
    if probe:                                        # nobody is working the queue: start a worker
        probe.close()
        _detached([sys.executable, "-I", "-X", "utf8", str(Path(__file__).resolve()), "worker"],
                  open(data_dir() / "worker.log", "a"))


def _kill_tree(pid):
    try:
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True)
        else:
            os.killpg(pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        pass


def worker(a):
    lock = _lock(data_dir() / "worker.lock")
    if not lock:
        return {"worker": "already running"}
    for r in all_runs():                             # a previous worker died mid-run: that run failed
        if r["state"] == "running":
            r.update(state="failed", message="interrupted (the app or computer stopped)", finished=_now()); save_run(r)
    idle = 0
    while True:
        queued = sorted((r for r in all_runs() if r["state"] == "queued"), key=lambda r: r["queued"])
        if not queued and idle < 20:                 # exit after ~10 s with nothing queued
            idle += 1; time.sleep(0.5); continue
        if not queued:
            lock.close()                             # let go, then look once more: a Run queued just now
            if not any(r["state"] == "queued" for r in all_runs()):   # would otherwise wait for nobody
                break
            lock = _lock(data_dir() / "worker.lock")
            if not lock:                             # another worker took over
                break
            idle = 0; continue
        idle = 0
        r = queued[0]
        r.update(state="running", started=_now(), message="")
        save_run(r)
        proc = _detached([sys.executable, "-I", "-X", "utf8", str(Path(__file__).resolve()), "_execute", r["id"]],
                         open(runs_dir() / r["id"] / "engine.log", "a"))
        r["pid"] = proc.pid; save_run(r)
        code = proc.wait()
        r = load_run(r["id"])
        r.pop("pid", None)
        if r.get("cancel"):
            r.pop("cancel"); r.update(state="cancelled", finished=_now())
        elif r["state"] == "running":                # _execute died without saying how it ended
            r.update(state="failed", message=f"stopped unexpectedly (exit {code})", finished=_now())
        save_run(r)
    return {"worker": "queue empty"}


def execute(a):
    """make one Run (called by the worker in its own process, so it can be cancelled as a whole)"""
    r = load_run(a.id)
    t = load_trip(r["trip"])
    s = settings()
    o = r["options"]
    mode = claude_mode(s)
    if mode == "api":
        key = get_key()
        if not key:
            r.update(state="failed", message="no Anthropic API key: add one in Settings", finished=_now())
            save_run(r); return None
        os.environ["ANTHROPIC_API_KEY"] = key
    os.environ["VLOG_VISION_MODEL"], os.environ["VLOG_PLAN_MODEL"] = s["vision_model"], s["plan_model"]
    opts = orchestrate.Options(style=o["style"], look=o["look"], beat=o["beat"], length=o["length"],
                               chapter_cards=o["chapter_cards"], skip_vertical=o["skip_vertical"],
                               review=o["review"], replan=o["replan"], claude=mode, encoder=encoder(s),
                               notes=t["notes"], music=t["music"], review_pages=False)
    try:
        res = orchestrate.run(runs_dir() / r["id"], t["folder"], opts, echo=False)
    except orchestrate.StepFailed as e:
        r = load_run(a.id)
        r.update(state="failed", message=str(e), failed_step=e.step, finished=_now())
        save_run(r); return None
    r = load_run(a.id)
    r["options"]["replan"] = False
    if res["state"] == "review":
        r.update(state="review", finished=_now())
    else:
        dest = Path(s["videos"]) / _safe(t["name"]) / f"{_safe(r['name'])}.mp4"
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(res["output"], dest)
        r.update(state="done", finished=_now(), output=str(dest),
                 result={k: res[k] for k in ("video_s", "lufs", "peak", "size_mb")})
    save_run(r)
    return None


def _safe(name):
    return re.sub(r'[<>:"/\\|?*]+', "-", name).strip(" .")


def estimate(a):
    """rough Claude cost of a new Run (or of re-planning one) before it starts"""
    t = load_trip(a.trip)
    done = 0
    if a.run:
        raw = runs_dir() / a.run / "analysis" / "raw"
        done = sum(1 for d in raw.iterdir() if (d / "vision_claude.json").exists()) if raw.exists() else 0
    s = settings()
    os.environ["VLOG_VISION_MODEL"], os.environ["VLOG_PLAN_MODEL"] = s["vision_model"], s["plan_model"]
    import importlib; importlib.reload(claude_api)
    low, high = claude_api.estimate(len(t["clips"]), vision_done=done)
    mode = claude_mode(s)
    return {"low_usd": low, "high_usd": high, "claude": mode, "clips": len(t["clips"]), "vision_cached": done,
            "note": ("billed to your Anthropic API key" if mode == "api"
                     else "uses your Claude Code plan instead of an API key: no per-run bill")}


# ---------- info / key / settings ----------
def info(a):
    s = settings()
    g = app_setup.gpu()
    return {"app": APP, "data": str(data_dir()), "videos": s["videos"], "styles": vlog_style.names(),
            "ffmpeg": bool(shutil.which("ffmpeg")), "bundled_ffmpeg": bool(runtime.bundled_ffmpeg()),
            "nvidia_gpu": g["name"], "gpu_ok": g["ok"], "claude_code": bool(shutil.which("claude")),
            "api_key": bool(get_key()), "claude": claude_mode(s), "encoder": encoder(s)}


def key(a):
    import keyring
    if a.action == "set":
        k = (os.environ.pop("VACATION_EDITOR_KEY_IN", "") or sys.stdin.read()).strip()   # never on the command line
        if not k.startswith("sk-ant-"):
            raise Fail("that doesn't look like an Anthropic API key (they start with sk-ant-)")
        keyring.set_password(KEYRING_SERVICE, KEYRING_USER, k)
    elif a.action == "delete":
        try:
            keyring.delete_password(KEYRING_SERVICE, KEYRING_USER)
        except keyring.errors.PasswordDeleteError:
            pass
    return {"api_key": bool(get_key()), "claude_code": bool(shutil.which("claude")), "claude": claude_mode()}


def settings_cmd(a):
    s = settings()
    if a.claude:
        s["claude"] = a.claude
    if a.encoder:
        s["encoder"] = a.encoder
    if a.videos:
        s["videos"] = str(Path(a.videos).expanduser().resolve())
    if a.privacy_seen:
        s["privacy_seen"] = True
    for k in ("vision_model", "plan_model"):
        if getattr(a, k):
            s[k] = getattr(a, k)
    save_settings(s)
    return s


# ---------- command line ----------
def main():
    p = argparse.ArgumentParser(prog="engine", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("info").set_defaults(fn=info)
    k = sub.add_parser("key"); k.add_argument("action", choices=["status", "set", "delete"]); k.set_defaults(fn=key)
    st = sub.add_parser("settings"); st.set_defaults(fn=settings_cmd)
    st.add_argument("--claude", choices=["auto", "api", "cli"]); st.add_argument("--encoder", choices=["nvenc", "x264"])
    st.add_argument("--videos"); st.add_argument("--vision-model"); st.add_argument("--plan-model")
    st.add_argument("--privacy-seen", action="store_true")
    x = sub.add_parser("estimate"); x.add_argument("--trip", required=True); x.add_argument("--run"); x.set_defaults(fn=estimate)

    tr = sub.add_parser("trips").add_subparsers(dest="sub", required=True)
    tr.add_parser("list").set_defaults(fn=lambda a: [trip_summary(load_trip(p.name)) for p in sorted(trips_dir().iterdir())
                                                       if (p / "trip.json").exists()])
    x = tr.add_parser("add"); x.add_argument("--folder", required=True); x.add_argument("--name")
    x.add_argument("--notes"); x.add_argument("--music"); x.set_defaults(fn=trips_add)
    x = tr.add_parser("update"); x.add_argument("id"); x.add_argument("--name"); x.add_argument("--notes")
    x.add_argument("--music"); x.set_defaults(fn=trips_update)
    x = tr.add_parser("locate"); x.add_argument("id"); x.add_argument("--folder", required=True); x.set_defaults(fn=trips_locate)
    x = tr.add_parser("delete-analysis"); x.add_argument("id"); x.set_defaults(fn=trips_delete_analysis)
    x = tr.add_parser("remove"); x.add_argument("id"); x.set_defaults(fn=trips_remove)

    ru = sub.add_parser("runs").add_subparsers(dest="sub", required=True)
    x = ru.add_parser("list"); x.add_argument("--trip")
    x.set_defaults(fn=lambda a: [run_summary(r) for r in all_runs() if not a.trip or r["trip"] == a.trip])
    x = ru.add_parser("create"); x.add_argument("--trip", required=True); x.add_argument("--style")
    x.add_argument("--look"); x.add_argument("--lut"); x.add_argument("--length"); x.add_argument("--name")
    for f in ("--no-beat", "--chapter-cards", "--skip-vertical", "--no-review"):
        x.add_argument(f, action="store_true")
    x.set_defaults(fn=runs_create)
    for name, fn in (("show", lambda a: run_summary(load_run(a.id))), ("render", runs_render),
                     ("replan", runs_replan), ("retry", runs_retry), ("review", runs_review), ("cancel", runs_cancel), ("remove", runs_remove), ("watch", runs_watch)):
        x = ru.add_parser(name); x.add_argument("id"); x.set_defaults(fn=fn)
    x = sub.add_parser("setup"); x.add_argument("action", choices=["status", "start", "cancel"])
    x.set_defaults(fn=lambda a: getattr(app_setup, a.action)())
    sub.add_parser("_setup").set_defaults(fn=lambda a: app_setup.run_setup())
    sub.add_parser("worker").set_defaults(fn=worker)
    x = sub.add_parser("_execute"); x.add_argument("id"); x.set_defaults(fn=execute)

    a = p.parse_args()
    runtime.prepare_env()                            # bundled ffmpeg, CUDA libraries, Whisper model
    try:
        out = a.fn(a)
    except Fail as e:
        print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False)); sys.exit(1)
    except Exception as e:                           # a bug or an unexpected problem: still answer in JSON
        import traceback
        traceback.print_exc(file=sys.stderr)
        print(json.dumps({"ok": False, "error": f"Something went wrong: {type(e).__name__}: {e}"}, ensure_ascii=False))
        sys.exit(1)
    if out is not None:
        print(json.dumps({"ok": True, "data": out}, ensure_ascii=False))


if __name__ == "__main__":
    main()
