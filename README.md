# vacation-edit

Turns a trip's clips into a finished travel vlog, on your own computer.

**Vacation Editor**, the desktop app (Windows and Linux, NVIDIA GPU): download it from
[Releases](https://github.com/cedricgaralde/vacation-editor/releases). See [app/README.md](app/README.md) for the
app and [packaging/README.md](packaging/README.md) for how the installers are built. MIT-licensed ([LICENSE](LICENSE)).

## Command line

One-command travel-vlog editor: drop clips (and a music track) into `footage/`, run

```bash
./make_vlog.sh --notes notes.txt
```

and get a finished, beat-cut, colour-graded `final.mp4`, in the `cinematic` style (J/L-cuts, speed ramps;
chapter cards with `--chapter-cards`) or the `classic` one (`--style classic`). See [pipeline/README.md](pipeline/README.md) for options,
requirements and how it works.

Setup:

```bash
uv venv .venv --python 3.12
uv pip install --python .venv/bin/python -r pipeline/requirements.txt
# optional, for the HTML review dashboards (--review):
git clone https://github.com/znyupup/ai-video-editing-skill.git
```

Needs ffmpeg, an NVIDIA GPU, and Claude Code (`claude` CLI) logged in.

## Changelog

### 2026-12-17
- **Custom LUT look**: pick your own `.cube` 3D LUT as a vlog's colour look (New vlog → Look → "Custom LUT
  file (.cube)…", or `--lut FILE.cube` on the command line). It's checked, copied into the vlog's folder and
  applied after the automatic colour correction. Use a creative LUT made for Rec.709 footage.
- LUT paths are now escaped for ffmpeg, so a Windows drive letter or a comma in a folder name no longer breaks
  the colour step.

### 2026-12-09
- Setup uses a CUDA 12 + cuDNN 9 already installed on the system, when it works, instead of downloading it.
- The AppImage build no longer fails while an older copy of the AppImage is running.

### 2026-12-08
- **The desktop app, Vacation Editor**: trips, new vlogs with live progress, settings, a review screen for the
  edit plan, in-app playback, and installers (Linux AppImage, Windows setup) with a first-launch Setup that
  downloads the CUDA libraries and the Whisper model.
- The Windows installer is packed on Linux (Inno Setup under Wine) in CI.
- Editing styles: `cinematic` (the default: J/L-cuts, speed ramps) and `classic`.
- Phone clips filmed upright are used, centred over a blurred copy of themselves, instead of skipped.
- Chapter cards are opt-in (`--chapter-cards`).
- The first version: the one-command travel-vlog pipeline (`make_vlog.sh`).
