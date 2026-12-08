#!/usr/bin/env bash
# Build the GDE GoZen video-playback extension for Vacation Editor and install it into app/addons/gde_gozen/.
# Godot 4 only plays Ogg Theora by itself; GoZen plays MP4/H.264 through FFmpeg.
#
#   build_gozen.sh            Linux x86_64 (debug + release)
#   build_gozen.sh windows    Windows x86_64 (release), cross-compiled with MinGW-w64 as GoZen itself does
#
# Differences from GoZen's own interactive build.py, on purpose:
#  - FFmpeg is configured LGPL-only (no --enable-gpl), static, decode-only, with only what a finished vlog and
#    phone/camera clips need (MP4/MOV/MKV; H.264, HEVC, AAC, MP3, PCM) and no auto-detected system libraries,
#    so nothing unexpected is linked in. No network, no hardware decoding.
#  - No libvpx/libaom/libressl (WebM alpha, AV1, HTTPS streaming): not needed, and they need nasm.
#  - SCons comes from a private venv, so nothing is installed system-wide.
# Needs: git, a C/C++ toolchain (gcc; x86_64-w64-mingw32-gcc for Windows), make, python3. ~5–10 minutes each.
set -euo pipefail

GOZEN_REPO="https://github.com/VoylinsGamedevJourney/gde_gozen.git"
GOZEN_COMMIT="fa01fc6128f8a6d08162c2b5ee28501f45a44bc1"      # 2026-11-21
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORK="$HERE/build"
SRC="$WORK/gozen"
DEST="$HERE/../addons/gde_gozen"
JOBS="$(nproc 2>/dev/null || echo 4)"
PLAT="${1:-linux}"
case "$PLAT" in linux|windows) ;; *) echo "usage: $0 [linux|windows]"; exit 2;; esac
FF="$WORK/ffmpeg-$PLAT"                # one FFmpeg build per platform, outside GoZen's tree
mkdir -p "$WORK"

if [ ! -d "$SRC/.git" ]; then
  git clone --quiet "$GOZEN_REPO" "$SRC"
fi
git -C "$SRC" fetch --quiet --depth 1 origin "$GOZEN_COMMIT" 2>/dev/null || true
git -C "$SRC" checkout --quiet "$GOZEN_COMMIT"
git -C "$SRC" submodule update --init --depth 1 ffmpeg godot_cpp

if [ ! -x "$WORK/venv/bin/scons" ]; then
  python3 -m venv "$WORK/venv"
  "$WORK/venv/bin/pip" install --quiet "scons==4.10.1"
fi

# ---------- FFmpeg: LGPL, static, decode only ----------
if [ "$PLAT" = linux ] && [ -f "$SRC/ffmpeg/bin/lib/libavcodec.a" ] && [ ! -L "$SRC/ffmpeg/bin" ] && [ ! -d "$FF/bin" ]; then
  mkdir -p "$FF"; mv "$SRC/ffmpeg/bin" "$FF/bin"; cp "$SRC/ffmpeg/config.h" "$FF/config.h"   # an earlier in-tree build
fi
if [ ! -f "$FF/bin/lib/libavcodec.a" ]; then
  echo "configuring FFmpeg for $PLAT (LGPL, decode only)…"
  rm -rf "$FF"; mkdir -p "$FF/src"
  git -C "$SRC/ffmpeg" archive --format=tar HEAD | tar -x -C "$FF/src"
  if [ "$PLAT" = windows ]; then
    target=(--target-os=mingw32 --cross-prefix=x86_64-w64-mingw32- --enable-w32threads)
  else
    target=(--target-os=linux --enable-pthreads --extra-cflags=-fPIC)
  fi
  ( cd "$FF/src"
    ./configure --prefix="$FF/bin" --disable-shared --enable-static --enable-pic --disable-asm \
      --arch=x86_64 "${target[@]}" --quiet \
      --disable-autodetect --disable-programs --disable-doc --disable-avdevice --disable-avfilter \
      --disable-network --disable-hwaccels --disable-everything \
      --enable-swscale --enable-swresample --enable-protocol=file,pipe \
      --enable-demuxer=mov,matroska,ogg,wav,mp3,aac \
      --enable-decoder=h264,hevc,aac,aac_latm,mp3,mp3float,flac,vorbis,opus,pcm_s16le,pcm_s24le,pcm_f32le,theora,vp8,vp9 \
      --enable-parser=h264,hevc,aac,aac_latm,mpegaudio,flac,vorbis,opus,vp8,vp9 \
      --enable-bsf=h264_mp4toannexb,hevc_mp4toannexb
    echo "compiling FFmpeg…"
    make -j"$JOBS" >/dev/null
    make install >/dev/null
    cp config.h "$FF/config.h" )
  rm -rf "$FF/src"
fi
grep -q "CONFIG_GPL 0" "$FF/config.h" || { echo "FFmpeg was configured with GPL parts: refusing"; exit 1; }
rm -rf "$SRC/ffmpeg/bin"; ln -s "$FF/bin" "$SRC/ffmpeg/bin"      # where GoZen's SConstruct looks

# ---------- the extension (link only what we built) ----------
python3 - "$SRC/SConstruct" <<'EOF'
import sys
p = sys.argv[1]; s = open(p).read()
s = s.replace('''    env.Append(LIBS=["tls", "ssl", "crypto", "vpx", "aom"])

    if arch != "arm64":
        env.Append(LIBS=["z"])
    env.Append(LIBS=["m", "pthread", "dl"])''', '''    env.Append(LIBS=["m", "pthread", "dl"])   # vacation-editor: no tls/vpx/aom/z''', 1)
s = s.replace('''    env.Append(LINKFLAGS=["-static"], LIBS=LIBS_COMMON)

    env.Append(LIBS=["vpx", "aom"])''', '''    env.Append(LINKFLAGS=["-static"], LIBS=LIBS_COMMON)   # vacation-editor: no vpx/aom''', 1)
open(p, "w").write(s)
EOF
targets=(template_debug template_release); [ "$PLAT" = windows ] && targets=(template_release)
for target in "${targets[@]}"; do
  echo "building the extension ($PLAT, $target)…"
  ( cd "$SRC" && "$WORK/venv/bin/scons" -j"$JOBS" platform=$PLAT arch=x86_64 target=$target >/dev/null )
done

# ---------- install into the app ----------
mkdir -p "$DEST/bin"
cp "$SRC"/test_room/addons/gde_gozen/{gozen.gdextension,video_playback.gd,plugin.cfg,plugin.gd,yuv_to_rgb_compatibility.gdshader,yuv_to_rgb_forward.gdshader,LICENSE,README.md,icon.svg} "$DEST/"
if [ "$PLAT" = windows ]; then
  cp "$SRC"/test_room/addons/gde_gozen/bin/libgozen.windows.template_release.x86_64.dll "$DEST/bin/"
else
  cp "$SRC"/test_room/addons/gde_gozen/bin/libgozen.linux.template_*.x86_64.so "$DEST/bin/"
fi
cp "$SRC/ffmpeg/COPYING.LGPLv2.1" "$DEST/FFMPEG-LICENSE.txt"
echo "GDE GoZen $GOZEN_COMMIT; FFmpeg $(cat "$SRC/ffmpeg/RELEASE" 2>/dev/null || echo '?') (LGPL, see FFMPEG-LICENSE.txt)" > "$DEST/BUILD-INFO.txt"
echo "installed into $DEST:"; ls -la "$DEST/bin"
