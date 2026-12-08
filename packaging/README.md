# Packaging: the installers

Vacation Editor ships as a **Linux AppImage** and a **Windows installer** (Inno Setup), attached to GitHub
Releases. Everything inside is pinned by version and checksum in [`pins.sh`](pins.sh) and
[`requirements-app.lock`](requirements-app.lock).

## What's inside (about 600 MB)

```
VacationEditor/
  vacation-editor | VacationEditor.exe   the Godot UI (the UI's files are embedded in it)
  libgozen.*                             in-app playback (GDE GoZen + LGPL FFmpeg, app/native/build_gozen.sh)
  python/                                python-build-standalone 3.12 + the app's packages
  pipeline/                              the engine and the editing pipeline, as in this repo
  ffmpeg/bin/                            BtbN's LGPL FFmpeg build (NVENC; no x264 or other GPL parts)
  LICENSES/
```

The UI finds `python/` and `pipeline/` beside its own executable (`app/scripts/engine_client.gd`); the engine
finds `ffmpeg/bin/` beside `pipeline/` (`pipeline/runtime.py`).

**Not inside:** NVIDIA's CUDA libraries (~1.4 GB download) and the Whisper large-v3 model (~3.1 GB). They'd
make the installer too big for GitHub (2 GiB per file), so the app's **Setup** downloads them on first launch
into its data folder, checking each against the SHA-256 in [`pipeline/setup_manifest.json`](../pipeline/setup_manifest.json).

## Build

On Linux, with `uv`, `curl`, `unzip`, a C/C++ toolchain, and for Windows `x86_64-w64-mingw32-gcc` (posix threads):

```bash
packaging/build.sh linux       # → build/VacationEditor-0.1.0-x86_64.AppImage
packaging/build.sh windows     # → build/windows/VacationEditor/
packaging/windows/iscc.sh      # → build/VacationEditor-0.1.0-setup.exe (Inno Setup under Wine; or on Windows:
                               #   iscc /DVERSION=0.1.0 packaging\windows\installer.iss)
```

The first build takes a while: it downloads Godot's export templates (1.3 GB) and builds the playback extension
(~10 minutes per platform). Downloads are cached in `build/cache/`.

## Release

Pushing a tag `v<version>` (matching `VERSION` in `pins.sh`) runs [`.github/workflows/release.yml`](../.github/workflows/release.yml),
which builds both and creates a **draft** release with the files and their checksums. Check the draft (and try
the Windows installer on a Windows PC) before pressing Publish.

## Testing an installed build without touching your own data

```bash
VACATION_EDITOR_DATA=/some/empty/dir HF_HOME=/some/empty/hf ./VacationEditor-0.1.0-x86_64.AppImage
```

`VACATION_EDITOR_DATA` is where trips, runs, settings and Setup's downloads go; an empty `HF_HOME` makes
Setup download the Whisper model even if this computer already has it cached.
