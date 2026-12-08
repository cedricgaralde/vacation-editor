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
