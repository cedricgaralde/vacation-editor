#!/usr/bin/env bash
# Build Vacation Editor for one platform, from pinned, checksummed parts (packaging/pins.sh):
#
#   packaging/build.sh linux      →  build/VacationEditor-<version>-x86_64.AppImage
#   packaging/build.sh windows    →  build/windows/VacationEditor/  (packaging/windows/installer.iss packs it)
#
# Both run on Linux (Windows is assembled from Windows builds of each part; the playback extension is
# cross-compiled with MinGW-w64). What ends up in build/<platform>/VacationEditor/:
#   the Godot UI (one executable, UI embedded) + the GoZen playback library beside it
#   python/      python-build-standalone 3.12 with the app's packages (packaging/requirements-app.lock)
#   pipeline/    the engine and the editing pipeline (this repo's pipeline/, as is)
#   ffmpeg/bin/  an LGPL FFmpeg with NVENC
#   LICENSES/    every licence that comes with what's inside
# Not inside: NVIDIA's CUDA libraries and the Whisper model; the app's Setup downloads them (pipeline/app_setup.py).
#
# Needs: bash, curl, tar, xz, unzip, uv (https://docs.astral.sh/uv), and for the playback extension gcc
# (+ x86_64-w64-mingw32-gcc for Windows). Downloads are cached in build/cache/.
set -euo pipefail
PLAT="${1:?usage: build.sh linux|windows}"
case "$PLAT" in linux|windows) ;; *) echo "usage: build.sh linux|windows"; exit 2;; esac
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=pins.sh
. "$ROOT/packaging/pins.sh"
FETCH="$ROOT/packaging/fetch.sh"
TOOLS="$ROOT/build/tools"
OUT="$ROOT/build/$PLAT/VacationEditor"
say() { printf '\n== %s\n' "$*"; }

rm -rf "$OUT"; mkdir -p "$OUT" "$TOOLS"

# ---------- Godot (editor + export templates), private to this build ----------
say "Godot $GODOT_VERSION"
GODOT="$TOOLS/godot/Godot_v${GODOT_VERSION}-stable_linux.x86_64"
if [ ! -x "$GODOT" ]; then
  mkdir -p "$TOOLS/godot"
  unzip -oq "$("$FETCH" "$GODOT_URL" "$GODOT_SHA512")" -d "$TOOLS/godot"
fi
export XDG_DATA_HOME="$TOOLS/xdg/data" XDG_CONFIG_HOME="$TOOLS/xdg/config" XDG_CACHE_HOME="$TOOLS/xdg/cache"
TPL="$XDG_DATA_HOME/godot/export_templates/${GODOT_VERSION}.stable"
want_tpl=$([ "$PLAT" = linux ] && echo linux_release.x86_64 || echo windows_release_x86_64.exe)
if [ ! -f "$TPL/$want_tpl" ]; then
  mkdir -p "$TPL"
  unzip -ojq "$("$FETCH" "$TEMPLATES_URL" "$TEMPLATES_SHA512")" "templates/$want_tpl" "templates/version.txt" -d "$TPL"
fi

# ---------- the playback extension ----------
lib=$([ "$PLAT" = linux ] && echo libgozen.linux.template_release.x86_64.so || echo libgozen.windows.template_release.x86_64.dll)
if [ ! -f "$ROOT/app/addons/gde_gozen/bin/$lib" ]; then
  say "building the playback extension ($PLAT)"
  "$ROOT/app/native/build_gozen.sh" "$PLAT"
fi

# ---------- export the UI ----------
say "exporting the UI"
"$GODOT" --headless --path "$ROOT/app" --import >/dev/null 2>&1 || true
exe=$([ "$PLAT" = linux ] && echo vacation-editor || echo VacationEditor.exe)
preset=$([ "$PLAT" = linux ] && echo Linux || echo Windows)
"$GODOT" --headless --path "$ROOT/app" --export-release "$preset" "$OUT/$exe" 2>&1 | grep -iE "error|warn" | grep -v "^WARNING: .*deprecated" || true
[ -f "$OUT/$exe" ] || { echo "export failed"; exit 1; }
[ -f "$OUT/$lib" ] || cp "$ROOT/app/addons/gde_gozen/bin/$lib" "$OUT/"

# ---------- Python and the app's packages ----------
say "Python + packages"
if [ "$PLAT" = linux ]; then
  tar -xzf "$("$FETCH" "$PY_LINUX_URL" "$PY_LINUX_SHA256")" -C "$OUT"
  SITE="$OUT/python/lib/python3.12/site-packages"; PYPLAT="x86_64-manylinux_2_28"
else
  tar -xzf "$("$FETCH" "$PY_WIN_URL" "$PY_WIN_SHA256")" -C "$OUT"
  SITE="$OUT/python/Lib/site-packages"; PYPLAT="x86_64-pc-windows-msvc"
fi
UV_CACHE_DIR="$ROOT/build/cache/uv" uv pip install --quiet --target "$SITE" --python-platform "$PYPLAT" \
  --python-version 3.12 --only-binary :all: --require-hashes --no-deps -r "$ROOT/packaging/requirements-app.lock"
# trim what an app never runs (pip itself, tests, the IDLE/tk GUI and other dev tools)
rm -rf "$OUT"/python/lib/python3.12/{idlelib,tkinter,turtledemo,ensurepip,lib2to3,test} \
       "$OUT"/python/Lib/{idlelib,tkinter,turtledemo,ensurepip,lib2to3,test} \
       "$OUT"/python/{lib/python3.12/site-packages,Lib/site-packages}/pip* \
       "$OUT"/python/{tcl,share} "$OUT"/python/lib/{tcl,tk,itcl,thread}* 2>/dev/null || true
find "$OUT/python" -name "__pycache__" -type d -prune -exec rm -rf {} +

# ---------- the pipeline ----------
say "pipeline"
mkdir -p "$OUT/pipeline"
(cd "$ROOT" && git ls-files --cached --others --exclude-standard pipeline) | while read -r f; do
  case "$f" in pipeline/requirements*.txt|pipeline/README.md) continue;; esac
  mkdir -p "$OUT/$(dirname "$f")"; cp "$ROOT/$f" "$OUT/$f"
done

# ---------- FFmpeg (LGPL, with NVENC) ----------
say "FFmpeg"
mkdir -p "$OUT/ffmpeg/bin" "$ROOT/build/tmp"
tmp="$(mktemp -d "$ROOT/build/tmp/ff.XXXX")"
if [ "$PLAT" = linux ]; then
  tar -xJf "$("$FETCH" "$FF_LINUX_URL" "$FF_LINUX_SHA256")" -C "$tmp"
  cp "$tmp"/*/bin/{ffmpeg,ffprobe} "$OUT/ffmpeg/bin/"
else
  unzip -q "$("$FETCH" "$FF_WIN_URL" "$FF_WIN_SHA256")" -d "$tmp"
  cp "$tmp"/*/bin/{ffmpeg,ffprobe}.exe "$OUT/ffmpeg/bin/"
fi
cp "$tmp"/*/LICENSE.txt "$OUT/ffmpeg/LICENSE.txt"
rm -rf "$tmp"
if [ "$PLAT" = linux ]; then
  cfg="$("$OUT/ffmpeg/bin/ffmpeg" -hide_banner -buildconf)"; enc="$("$OUT/ffmpeg/bin/ffmpeg" -hide_banner -encoders)"
  [[ "$cfg" == *--enable-gpl* ]] && { echo "this FFmpeg is a GPL build: refusing"; exit 1; }
  [[ "$enc" == *h264_nvenc* ]] || { echo "this FFmpeg has no NVENC"; exit 1; }
fi

# ---------- licences ----------
say "licences"
L="$OUT/LICENSES"; mkdir -p "$L"
cp "$ROOT/LICENSE" "$L/VacationEditor-MIT.txt"
cp "$ROOT/app/addons/gde_gozen/LICENSE" "$L/GDE-GoZen-LGPL-2.1.txt"
cp "$ROOT/app/addons/gde_gozen/FFMPEG-LICENSE.txt" "$L/FFmpeg-in-GoZen-LGPL-2.1.txt"
cp "$OUT/ffmpeg/LICENSE.txt" "$L/FFmpeg-LGPL.txt"
cp "$ROOT/pipeline/fonts/OFL.txt" "$L/NotoSans-OFL.txt"
find "$OUT/python" -maxdepth 4 -name "LICENSE.txt" -path "*python3*" -o -maxdepth 2 -name "LICENSE.txt" | head -1 | xargs -r -I{} cp {} "$L/Python-PSF.txt"
cat > "$L/README.txt" <<EOF
Vacation Editor $VERSION is MIT-licensed (VacationEditor-MIT.txt). It comes with:
- Godot Engine $GODOT_VERSION (MIT, https://godotengine.org/license), which the UI is made with
- GDE GoZen (LGPL-2.1) with a decode-only FFmpeg (LGPL-2.1), for playing vlogs inside the app; built from source
  by app/native/build_gozen.sh in https://github.com/cedricgaralde/vacation-editor
- FFmpeg (LGPL), from BtbN/FFmpeg-Builds ($( [ "$PLAT" = linux ] && echo "$FF_LINUX_URL" || echo "$FF_WIN_URL" ))
- CPython 3.12 (PSF licence), from astral-sh/python-build-standalone
- Python packages: each one's licence is in python/…/site-packages/<package>.dist-info/
- Noto Sans (SIL Open Font Licence 1.1)
Downloaded by the app's Setup, not included: NVIDIA's CUDA libraries (NVIDIA's licence, shown on PyPI) and the
Whisper large-v3 model (MIT, converted by Systran for faster-whisper).
EOF
echo "Vacation Editor $VERSION ($PLAT); built $(date -u +%Y-%m-%dT%H:%MZ) from $(cd "$ROOT" && git rev-parse --short HEAD)" > "$OUT/VERSION.txt"

say "assembled $OUT ($(du -sh "$OUT" | cut -f1))"

# ---------- package ----------
if [ "$PLAT" = linux ]; then
  "$ROOT/packaging/linux/appimage.sh"
else
  echo "next, on Windows: iscc packaging\\windows\\installer.iss   (or packaging/windows/iscc.sh with Wine)"
fi
