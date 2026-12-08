#!/usr/bin/env bash
# Pack the Windows installer on Linux, with Inno Setup running under Wine (in a private Wine prefix):
#   packaging/windows/iscc.sh      →  build/VacationEditor-<version>-setup.exe
# Run packaging/build.sh windows first. CI does the same (under xvfb-run, as it has no display).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
. "$ROOT/packaging/pins.sh"
[ -f "$ROOT/build/windows/VacationEditor/VacationEditor.exe" ] || { echo "run packaging/build.sh windows first"; exit 1; }
export WINEPREFIX="$ROOT/build/tools/wine" WINEDEBUG=-all
ISCC="$WINEPREFIX/drive_c/InnoSetup/ISCC.exe"
if [ ! -f "$ISCC" ]; then
  setup="$("$ROOT/packaging/fetch.sh" "$INNO_URL" "$INNO_SHA256")"
  wine "$setup" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /CURRENTUSER /DIR='C:\InnoSetup' >/dev/null 2>&1
fi
cd "$ROOT/packaging/windows"
wine "$ISCC" /Q "/DVERSION=$VERSION" installer.iss
wineserver -k 2>/dev/null || true          # Inno Setup's installer leaves its editor open: close it
ls -la "$ROOT"/build/VacationEditor-"$VERSION"-setup.exe
