"""Where the app's tools live, so the pipeline runs the same from this repo and from an installed app.

- Installed, the app carries its own ffmpeg in <bundle>/ffmpeg/bin (an LGPL build with NVENC); from the repo,
  the system's ffmpeg is used.
- The CUDA libraries and the Whisper model are too big for the installer: the app's Setup downloads them into
  <data>/runtime on first launch (see app_setup.py), unless this computer already has them: a CUDA 12 cuBLAS and
  cuDNN 9 installed system-wide (system_cuda()), or the model in the Hugging Face cache. From the repo, the venv's
  pip-installed CUDA libraries are used as before.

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
    """folders holding the CUDA libraries: Setup's download first, then any pip-installed ones (the repo's venv),
    then a system-wide install that works (system_cuda)"""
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
    if not found:
        found = [d for d in (system_cuda() or []) if d]
    return found


# What CTranslate2 (Whisper) loads: cuBLAS from CUDA 12 and cuDNN 9 built for CUDA 12. CUDA 11 or 13 won't do.
_LIBS = (["cublasLt64_12.dll", "cublas64_12.dll", "cudnn64_9.dll"] if WIN
         else ["libcublasLt.so.12", "libcublas.so.12", "libcudnn.so.9"])
_system = False


def _system_candidates():
    """folders where a system-wide CUDA 12 / cuDNN 9 usually is; "" = wherever the system loader finds it"""
    env = [p for p in os.environ.get("PATH" if WIN else "LD_LIBRARY_PATH", "").split(os.pathsep) if p]
    if WIN:
        pf = os.environ.get("ProgramFiles", r"C:\Program Files")
        cuda = [os.environ[k] for k in sorted(os.environ, reverse=True) if k.upper().startswith("CUDA_PATH_V12")]
        cuda += sorted(glob.glob(pf + r"\NVIDIA GPU Computing Toolkit\CUDA\v12.*"), reverse=True)
        dirs = [str(Path(c) / "bin") for c in cuda]
        dirs += sorted(glob.glob(pf + r"\NVIDIA\CUDNN\v9.*\bin\12.*"), reverse=True)   # cuDNN 9's installer
        dirs += sorted(glob.glob(pf + r"\NVIDIA\CUDNN\v9.*\bin"), reverse=True)
        return dirs + env
    dirs = sorted(glob.glob("/usr/local/cuda-12*/lib64"), reverse=True)
    dirs += ["/usr/local/cuda/lib64", "/opt/cuda/lib64", "/usr/lib/x86_64-linux-gnu", "/usr/lib64", "/usr/lib"]
    return [""] + env + dirs


def system_cuda():
    """the folders a system-wide install of the CUDA libraries Whisper needs is in, if it loads and is the right
    version (None if there's none); [""] = the system's loader finds it by itself"""
    global _system
    if _system is not False:
        return _system
    import ctypes
    _system = None
    where = {}
    for name in _LIBS:
        for d in _system_candidates():
            path = str(Path(d) / name) if d else name
            if d and not Path(path).is_file():
                continue
            try:
                if WIN:
                    for dd in set(where.values()) | {d}:
                        if dd and Path(dd).is_dir():
                            os.add_dll_directory(dd)
                lib = ctypes.CDLL(path)
            except OSError:
                continue
            where[name] = d
            break
        else:
            return None
    try:
        cudart = lib.cudnnGetCudartVersion()        # the CUDA this cuDNN was built for, e.g. 12080
    except Exception:
        return None
    if cudart // 1000 != 12:
        return None
    _system = sorted(set(where.values()), key=lambda d: (d == "", d))
    return _system


def whisper_model():
    """the Whisper model to load: Setup's download if there is one, else the name (Hugging Face cache / download)"""
    d = runtime_dir() / "whisper" / WHISPER
    return str(d) if (d / ".complete").exists() else "large-v3"


def filter_path(p):
    """a file path as a value inside an ffmpeg filtergraph (lut3d=file=...): Windows drive colons,
    quotes and commas would otherwise be read as filter syntax. Escaped once for the option, once for the graph."""
    s = Path(p).as_posix()
    for c in "\\':":
        s = s.replace(c, "\\" + c)
    for c in "\\'[],;":
        s = s.replace(c, "\\" + c)
    return s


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
