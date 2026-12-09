#!/usr/bin/env bash
# Pack build/linux/VacationEditor/ (from packaging/build.sh linux) into an AppImage:
#   build/VacationEditor-<version>-x86_64.AppImage
# An AppImage is one file that runs on most Linux systems without installing: make it executable and open it.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
. "$ROOT/packaging/pins.sh"
SRC="$ROOT/build/linux/VacationEditor"
APPDIR="$ROOT/build/linux/AppDir"
OUTFILE="$ROOT/build/VacationEditor-$VERSION-x86_64.AppImage"
[ -x "$SRC/vacation-editor" ] || { echo "run packaging/build.sh linux first"; exit 1; }

rm -rf "$APPDIR"; mkdir -p "$APPDIR"
cp -a "$SRC" "$APPDIR/VacationEditor"
cp "$ROOT/packaging/icons/vacation-editor.png" "$APPDIR/vacation-editor.png"
cp "$ROOT/packaging/icons/vacation-editor.png" "$APPDIR/.DirIcon"
cat > "$APPDIR/vacation-editor.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Vacation Editor
Comment=Turns a trip's clips into a finished travel vlog
Exec=vacation-editor
Icon=vacation-editor
Categories=AudioVideo;Video;
Terminal=false
X-AppImage-Version=$VERSION
EOF
cat > "$APPDIR/AppRun" <<'EOF'
#!/bin/sh
# Start the UI; it finds python/, pipeline/ and ffmpeg/ beside its own executable.
HERE="$(dirname "$(readlink -f "$0")")"
exec "$HERE/VacationEditor/vacation-editor" "$@"
EOF
chmod +x "$APPDIR/AppRun"

TOOL="$("$ROOT/packaging/fetch.sh" "$APPIMAGETOOL_URL" "$APPIMAGETOOL_SHA256")"
chmod +x "$TOOL"
RUNTIME="$("$ROOT/packaging/fetch.sh" "$APPIMAGE_RUNTIME_URL" "$APPIMAGE_RUNTIME_SHA256")"
# --appimage-extract-and-run: works where FUSE isn't available (CI containers)
# build beside it, then rename: works even while the previous AppImage is running ("Text file busy")
rm -f "$OUTFILE.new"
ARCH=x86_64 "$TOOL" --appimage-extract-and-run --no-appstream --comp zstd --runtime-file "$RUNTIME" "$APPDIR" "$OUTFILE.new" >/dev/null
mv -f "$OUTFILE.new" "$OUTFILE"
echo "built $OUTFILE ($(du -h "$OUTFILE" | cut -f1))"
