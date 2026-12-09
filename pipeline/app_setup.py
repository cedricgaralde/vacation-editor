"""The app's first-launch Setup: the GPU check, and downloading what is too big for the installer.

What gets downloaded is pinned in setup_manifest.json (URL, size and SHA-256 of every file):
  - NVIDIA's CUDA libraries (cuBLAS, cuDNN, NVRTC) as their PyPI wheels, unpacked into <data>/runtime/cuda
  - the Whisper model (faster-whisper-large-v3) into <data>/runtime/whisper
Downloads resume where they stopped (HTTP range requests on a .part file), every file is checked against its
hash before it is used, and a part that doesn't match is thrown away. The download runs in its own background
process (like the Run worker) and reports to <data>/runtime/setup.json, which the app polls.
"""
import hashlib, json, os, re, shutil, subprocess, sys, time, urllib.request, zipfile
from pathlib import Path

import runtime

MANIFEST = json.loads((runtime.PIPE / "setup_manifest.json").read_text())
OS = "windows" if runtime.WIN else "linux"
CHUNK = 1 << 20
UA = "vacation-editor-setup"


def _cuda_items():
    return MANIFEST["cuda"][OS]


def _whisper_items():
    return MANIFEST["whisper"]["files"]


def _marker(kind):
    return runtime.runtime_dir() / kind / ".complete" if kind == "cuda" else \
        runtime.runtime_dir() / "whisper" / runtime.WHISPER / ".complete"


def _stamp(items):
    return hashlib.sha256("".join(i["sha256"] for i in items).encode()).hexdigest()[:16]


def _installed(kind):
    m = _marker(kind)
    items = _cuda_items() if kind == "cuda" else _whisper_items()
    return m.exists() and m.read_text().strip() == _stamp(items)


def cuda_ready():
    if _installed("cuda"):
        return True
    # running from the repo: the venv has the CUDA libraries pip-installed
    sub = "bin" if runtime.WIN else "lib"
    names = {Path(d).parts[-2] for d in runtime.cuda_lib_dirs() if Path(d).name == sub}
    # or this computer has them installed system-wide (CUDA 12 + cuDNN 9)
    return {"cublas", "cudnn"} <= names or runtime.system_cuda() is not None


def whisper_ready():
    if _installed("whisper"):
        return True
    hub = Path(os.environ.get("HF_HOME", Path.home() / ".cache" / "huggingface")) / "hub"
    return any(hub.glob("models--Systran--faster-whisper-large-v3/snapshots/*/model.bin"))


# ---------- the GPU ----------
def _ver(v):
    return tuple(int(x) for x in re.findall(r"\d+", v)[:3])


def gpu():
    """the NVIDIA GPU and driver, and whether they're enough for CUDA 12 (Whisper) and NVENC (rendering)"""
    need = MANIFEST["driver_min"][OS]
    smi = shutil.which("nvidia-smi")
    if not smi and runtime.WIN:
        cand = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "nvidia-smi.exe"
        smi = str(cand) if cand.exists() else None
    if not smi:
        return {"ok": False, "name": "", "driver": "", "need": need,
                "message": "No NVIDIA graphics card was found (or its driver isn't installed). Vacation Editor "
                           f"needs one to transcribe and render: an NVIDIA GPU with driver {need} or newer."}
    try:
        out = subprocess.run([smi, "--query-gpu=name,driver_version", "--format=csv,noheader"],
                             capture_output=True, text=True, timeout=15).stdout.strip().splitlines()
        name, driver = [x.strip() for x in out[0].split(",")[:2]]
    except Exception:
        return {"ok": False, "name": "", "driver": "", "need": need,
                "message": "The NVIDIA driver didn't answer (nvidia-smi failed). Try restarting, or reinstall the driver."}
    if _ver(driver) < _ver(need):
        return {"ok": False, "name": name, "driver": driver, "need": need,
                "message": f"Your NVIDIA driver ({driver}) is too old: Vacation Editor needs {need} or newer. "
                           "Update it from nvidia.com or your system's driver manager."}
    return {"ok": True, "name": name, "driver": driver, "need": need, "message": ""}


# ---------- status ----------
def _progress_file():
    return runtime.runtime_dir() / "setup.json"


def _read_progress():
    try:
        return json.loads(_progress_file().read_text())
    except Exception:
        return {}


def status():
    cuda, whisper = cuda_ready(), whisper_ready()
    todo = ([] if cuda else _cuda_items()) + ([] if whisper else _whisper_items())
    total = sum(i["size"] for i in todo)
    p = _read_progress()
    if p.get("state") == "running" and not _setup_alive():
        p.update(state="failed", message="the download stopped (the app or computer was closed): resume it")
    free = shutil.disk_usage(runtime.data_dir()).free
    return {"ready": cuda and whisper, "cuda": cuda, "whisper": whisper, "download_bytes": total,
            "disk_needed": _disk_needed(cuda, whisper), "disk_free": free, "gpu": gpu(),
            "progress": p}


def _disk_needed(cuda, whisper):
    """room for the downloads plus the unpacked libraries (a wheel unpacks to ~1.6× its size)"""
    need = 0
    if not cuda:
        need += int(sum(i["size"] for i in _cuda_items()) * 2.7)
    if not whisper:
        need += sum(i["size"] for i in _whisper_items())
    return need


# ---------- the background download ----------
def _lock_path():
    return runtime.runtime_dir() / "setup.lock"


def _setup_alive():
    """is a Setup process holding the lock?"""
    from engine import _lock
    fh = _lock(_lock_path())
    if fh:
        fh.close()
        return False
    return True


class Progress:
    def __init__(self, total):
        self.d = {"state": "running", "total": total, "done": 0, "item": "", "message": "", "started": time.time(),
                  "pid": os.getpid()}
        self.base = 0
        self.last = 0

    def save(self, force=False):
        now = time.time()
        if force or now - self.last > 0.4:
            self.last = now
            tmp = _progress_file().with_suffix(".tmp")
            tmp.write_text(json.dumps(self.d))
            tmp.replace(_progress_file())

    def item(self, label):
        self.d["item"] = label
        self.save(True)

    def add(self, n):
        self.d["done"] += n
        self.save()


def _download(item, dest, prog):
    """fetch one file to dest (resuming a .part), check its size and SHA-256; returns dest"""
    if dest.exists() and dest.stat().st_size == item["size"]:
        prog.add(item["size"])
        return dest
    part = dest.with_name(dest.name + ".part")
    h = hashlib.sha256()
    have = part.stat().st_size if part.exists() else 0
    if have > item["size"]:
        part.unlink(); have = 0
    if have:
        with open(part, "rb") as f:                   # hash what's already there, then carry on from it
            for b in iter(lambda: f.read(CHUNK), b""):
                h.update(b)
        prog.add(have)
    for attempt in range(6):
        try:
            if have >= item["size"]:
                break
            req = urllib.request.Request(item["url"], headers={"User-Agent": UA, "Range": f"bytes={have}-"})
            with urllib.request.urlopen(req, timeout=60) as r:
                if have and r.status != 206:           # the server ignored the range: start over
                    part.unlink(); h = hashlib.sha256(); prog.add(-have); have = 0
                with open(part, "ab") as f:
                    for b in iter(lambda: r.read(CHUNK), b""):
                        f.write(b); h.update(b); have += len(b); prog.add(len(b))
            break
        except Exception as e:                        # a dropped connection: wait a little and resume
            if attempt == 5:
                raise RuntimeError(f"couldn't download {item['name']}: {e}")
            time.sleep(2 + attempt * 3)
    if have != item["size"] or h.hexdigest() != item["sha256"]:
        part.unlink(missing_ok=True)
        raise RuntimeError(f"{item['name']} didn't match its checksum, so it was thrown away: try again")
    part.replace(dest)
    return dest


def _install_cuda(prog):
    root = runtime.runtime_dir() / "cuda"
    root.mkdir(exist_ok=True)
    dl = runtime.runtime_dir() / "downloads"
    dl.mkdir(parents=True, exist_ok=True)
    for i, item in enumerate(_cuda_items(), 1):
        done = root / f".unpacked-{item['sha256'][:16]}"
        if done.exists():                              # unpacked before a pause: nothing to do
            prog.add(item["size"])
            continue
        prog.item(f"CUDA libraries ({i} of {len(_cuda_items())})")
        whl = _download(item, dl / item["name"], prog)
        prog.item(f"Unpacking CUDA libraries ({i} of {len(_cuda_items())})")
        with zipfile.ZipFile(whl) as z:                # a wheel is a zip; only its nvidia/ folder is needed
            for m in z.namelist():
                if m.startswith("nvidia/") and not m.endswith("/"):
                    z.extract(m, root)
        done.write_text(item["name"])
        whl.unlink()
    _marker("cuda").write_text(_stamp(_cuda_items()))
    shutil.rmtree(dl, ignore_errors=True)


def _install_whisper(prog):
    d = runtime.runtime_dir() / "whisper" / runtime.WHISPER
    d.mkdir(parents=True, exist_ok=True)
    prog.item("Whisper speech model")
    for item in _whisper_items():
        _download(item, d / item["name"], prog)
    _marker("whisper").write_text(_stamp(_whisper_items()))


def run_setup():
    """the background process: download and install whatever is missing"""
    from engine import _lock
    runtime.runtime_dir().mkdir(parents=True, exist_ok=True)
    lock = _lock(_lock_path())
    if not lock:
        return {"setup": "already running"}
    cuda, whisper = cuda_ready(), whisper_ready()
    todo = ([] if cuda else _cuda_items()) + ([] if whisper else _whisper_items())
    prog = Progress(sum(i["size"] for i in todo))
    prog.save(True)
    try:
        if not cuda:
            _install_cuda(prog)
        if not whisper:
            _install_whisper(prog)
    except Exception as e:
        prog.d.update(state="failed", message=str(e)); prog.save(True)
        return {"setup": "failed", "message": str(e)}
    prog.d.update(state="done", item="", done=prog.d["total"]); prog.save(True)
    return {"setup": "done"}


def start():
    """start the background download (if it isn't running already)"""
    from engine import _detached, Fail
    st = status()
    if st["ready"]:
        return st
    if st["disk_free"] < st["disk_needed"]:
        raise Fail(f"Not enough free space: Setup needs {st['disk_needed'] / 1e9:.1f} GB in "
                   f"{runtime.data_dir()}, and {st['disk_free'] / 1e9:.1f} GB is free.")
    if not _setup_alive():
        runtime.runtime_dir().mkdir(parents=True, exist_ok=True)
        _progress_file().write_text(json.dumps({"state": "running", "total": st["download_bytes"], "done": 0,
                                                "item": "Starting…", "message": ""}))
        _detached([sys.executable, "-I", "-X", "utf8", str(runtime.PIPE / "engine.py"), "_setup"],
                  open(runtime.runtime_dir() / "setup.log", "a"))
    return status()


def cancel():
    from engine import _kill_tree
    p = _read_progress()
    if p.get("state") == "running" and p.get("pid") and _setup_alive():
        _kill_tree(p["pid"])
        for _ in range(20):
            if not _setup_alive():
                break
            time.sleep(0.25)
    if p:
        p.update(state="paused", message="")
        _progress_file().write_text(json.dumps(p))
    return status()
