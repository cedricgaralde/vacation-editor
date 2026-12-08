#!/usr/bin/env bash
# Build the GDE GoZen video-playback extension for Vacation Editor (Linux x86_64) and install it into
# app/addons/gde_gozen/. Godot 4 only plays Ogg Theora by itself; GoZen plays MP4/H.264 through FFmpeg.
#
# Differences from GoZen's own interactive build.py, on purpose:
#  - FFmpeg is configured LGPL-only (no --enable-gpl), static, decode-only, with only what a finished vlog and
#    phone/camera clips need (MP4/MOV/MKV; H.264, HEVC, AAC, MP3, PCM) and no auto-detected system libraries,
#    so nothing unexpected is linked in. No network, no hardware decoding.
#  - No libvpx/libaom/libressl (WebM alpha, AV1, HTTPS streaming): not needed, and they need nasm.
#  - SCons comes from a private venv, so nothing is installed system-wide.
# Needs: git, a C/C++ toolchain (gcc), make, python3. Takes ~5–10 minutes.
set -euo pipefail

GOZEN_REPO="https://github.com/VoylinsGamedevJourney/gde_gozen.git"
GOZEN_COMMIT="fa01fc6128f8a6d08162c2b5ee28501f45a44bc1"      # 2026-11-21
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORK="$HERE/build"
SRC="$WORK/gozen"
DEST="$HERE/../addons/gde_gozen"
JOBS="$(nproc 2>/dev/null || echo 4)"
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
if [ ! -f "$SRC/ffmpeg/bin/lib/libavcodec.a" ]; then
  echo "configuring FFmpeg (LGPL, decode only)…"
  ( cd "$SRC/ffmpeg"
    [ -f ffbuild/config.mak ] && make distclean >/dev/null 2>&1 || true
    ./configure --prefix=./bin --disable-shared --enable-static --enable-pic --disable-asm \
      --arch=x86_64 --target-os=linux --enable-pthreads --extra-cflags=-fPIC --quiet \
      --disable-autodetect --disable-programs --disable-doc --disable-avdevice --disable-avfilter \
      --disable-network --disable-hwaccels --disable-everything \
      --enable-swscale --enable-swresample --enable-protocol=file,pipe \
      --enable-demuxer=mov,matroska,ogg,wav,mp3,aac \
      --enable-decoder=h264,hevc,aac,aac_latm,mp3,mp3float,flac,vorbis,opus,pcm_s16le,pcm_s24le,pcm_f32le,theora,vp8,vp9 \
      --enable-parser=h264,hevc,aac,aac_latm,mpegaudio,flac,vorbis,opus,vp8,vp9 \
      --enable-bsf=h264_mp4toannexb,hevc_mp4toannexb
    echo "compiling FFmpeg…"
    make -j"$JOBS" >/dev/null
    make install >/dev/null )
fi
grep -q "CONFIG_GPL 0" "$SRC/ffmpeg/config.h" || { echo "FFmpeg was configured with GPL parts: refusing"; exit 1; }

# ---------- the extension (link only what we built) ----------
python3 - "$SRC/SConstruct" <<'EOF'
import sys
p = sys.argv[1]; s = open(p).read()
s = s.replace('''    env.Append(LIBS=["tls", "ssl", "crypto", "vpx", "aom"])

    if arch != "arm64":
        env.Append(LIBS=["z"])
    env.Append(LIBS=["m", "pthread", "dl"])''', '''    env.Append(LIBS=["m", "pthread", "dl"])   # vacation-editor: no tls/vpx/aom/z''', 1)
open(p, "w").write(s)
EOF
for target in template_debug template_release; do
  echo "building the extension ($target)…"
  ( cd "$SRC" && "$WORK/venv/bin/scons" -j"$JOBS" platform=linux arch=x86_64 target=$target >/dev/null )
done

# ---------- install into the app ----------
mkdir -p "$DEST/bin"
cp "$SRC"/test_room/addons/gde_gozen/{gozen.gdextension,video_playback.gd,plugin.cfg,plugin.gd,yuv_to_rgb_compatibility.gdshader,yuv_to_rgb_forward.gdshader,LICENSE,README.md,icon.svg} "$DEST/"
cp "$SRC"/test_room/addons/gde_gozen/bin/libgozen.linux.template_*.x86_64.so "$DEST/bin/"
cp "$SRC/ffmpeg/COPYING.LGPLv2.1" "$DEST/FFMPEG-LICENSE.txt"
echo "GDE GoZen $GOZEN_COMMIT; FFmpeg $(cat "$SRC/ffmpeg/RELEASE" 2>/dev/null || echo '?') (LGPL, see FFMPEG-LICENSE.txt)" > "$DEST/BUILD-INFO.txt"
echo "installed into $DEST:"; ls -la "$DEST/bin"
