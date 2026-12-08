"""Where the app's tools live, so the pipeline runs the same from this repo and from an installed app.

- Installed, the app carries its own ffmpeg in <bundle>/ffmpeg/bin (an LGPL build with NVENC); from the repo,
  the system's ffmpeg is used.
- The CUDA libraries and the Whisper model are too big for the installer: the app's Setup downloads them into
  <data>/runtime on first launch (see app_setup.py). From the repo, the venv's pip-installed CUDA libraries and
  the Hugging Face cache are used as before.

prepare_env() puts all of that on the paths of this process, so every script the engine starts inherits it.
"""
import glob, os, sys
from pathlib import Path

PIPE = Path(__file__).resolve().parent
BUNDLE = PIPE.parent
WIN = sys.platform == "win32"
WHISPER = "faster-whisper-large-v3"


def data_dir():
    if os.environ.get("VACATION_EDITOR_DATA"):
        d = Path(os.environ["VACATION_EDITOR_DATA"])
    elif WIN:
        d = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "VacationEditor"
    else:
        d = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "vacation-editor"
    d.mkdir(parents=True, exist_ok=True)
    return d


def runtime_dir():
    d = data_dir() / "runtime"
    d.mkdir(exist_ok=True)
    return d


def bundled_ffmpeg():
    d = BUNDLE / "ffmpeg" / "bin"
    return d if (d / ("ffmpeg.exe" if WIN else "ffmpeg")).exists() else None


def cuda_lib_dirs():
    """folders holding the CUDA libraries: Setup's download first, then any pip-installed ones (the repo's venv)"""
    sub = "bin" if WIN else "lib"
    roots = [runtime_dir() / "cuda"]
    try:
        import site
        roots += [Path(p) for p in site.getsitepackages()]
    except Exception:
        pass
    found = []
    for root in roots:
        found += sorted(glob.glob(str(root / "nvidia" / "*" / sub)))
    return found


def whisper_model():
    """the Whisper model to load: Setup's download if there is one, else the name (Hugging Face cache / download)"""
    d = runtime_dir() / "whisper" / WHISPER
    return str(d) if (d / ".complete").exists() else "large-v3"


def prepare_env():
    env = os.environ
    sep = os.pathsep
    ff = bundled_ffmpeg()
    if ff and not env.get("PATH", "").startswith(str(ff)):
        env["PATH"] = str(ff) + sep + env.get("PATH", "")
    libs = cuda_lib_dirs()
    if libs:
        var = "PATH" if WIN else "LD_LIBRARY_PATH"
        have = env.get(var, "").split(sep)
        env[var] = sep.join([d for d in libs if d not in have] + [p for p in have if p])
    env["VLOG_WHISPER_MODEL"] = whisper_model()
    env.setdefault("PYTHONIOENCODING", "utf-8")
