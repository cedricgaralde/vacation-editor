# Vacation Editor (app)

The desktop UI, made with **Godot 4.7.2** (GDScript). It does no work itself: every action is a command to the
Python engine in `../pipeline/engine.py`, which answers in JSON. See
[docs/adr/0001](../docs/adr/0001-local-app-godot-ui-python-engine.md) for why it's built this way.

## Run it (development)

```bash
uv venv .venv --python 3.12 && uv pip install --python .venv/bin/python -r pipeline/requirements.txt   # once
godot --path app
```

In-app playback needs the GDE GoZen extension (FFmpeg through a GDExtension; Godot alone only plays Ogg
Theora). Build it once — about 10 minutes, nothing installed system-wide:

```bash
app/native/build_gozen.sh      # → app/addons/gde_gozen/ (FFmpeg LGPL, decode-only; see the script's header)
godot --headless --path app --import
```

Without it, "Play" opens the vlog in the system's video player instead.

From the repo, the app uses `../.venv` and `../pipeline/engine.py`; installed, it uses the `python/` and `pipeline/`
folders beside its executable (see [packaging/](../packaging/README.md)); `VACATION_EDITOR_PYTHON` and
`VACATION_EDITOR_ENGINE` override both. Its data lives in the system's app-data folder
(`~/.local/share/vacation-editor` on Linux); set `VACATION_EDITOR_DATA` to use another one, e.g. for testing.
Closing the window doesn't stop a vlog that's being made: the engine's worker keeps going in the background.

## Screens (v1)

- **Setup** (first launch): checks the NVIDIA GPU and driver, and downloads NVIDIA's CUDA libraries and the
  Whisper model (~4.5 GB, resumable, checksummed). Trips and finished vlogs work meanwhile; making a vlog waits.
- **Trips**: add a folder of clips (it stays where it is and is only read); notes, music, missing/moved footage.
- **Vlogs** per trip: a new vlog (style, look or your own .cube LUT, length, options, Claude cost estimate), live progress, cancel,
  render / new plan after review, play, show in folder, try again.
- **Review**: the edit plan as it will play — every section in order, every cut with a frame from its middle,
  its length, what it's for (establishing / talking / b-roll), what you'll hear (speech, sound leading in or a
  line running on, music under a speed ramp), vertical clips and anything written on screen. Render or make a
  new plan from there.
- **Player**: finished vlogs play inside the app (play/pause, seek, time; space toggles), or open in the
  system's player / show in folder.
- **Settings**: Claude through an API key (kept in the system keychain) or Claude Code; encoder; output folder.
- A first-launch note on what leaves the computer (only what Claude needs, sent to Anthropic).

Coming next: changing the plan by hand on the review screen.

## Screenshots without a person at the screen

```bash
godot --path app -- --screenshot=/tmp/main.png [--open=new|settings|privacy|setup|review|player]   (sound is muted)
```

## Third-party

- [GDE GoZen](https://github.com/VoylinsGamedevJourney/gde_gozen) (LGPL-2.1), built from source by
  `native/build_gozen.sh` at a pinned commit; its files in `addons/gde_gozen/` keep their LGPL licence.
- [FFmpeg](https://ffmpeg.org) 7.1 (LGPL-2.1), linked into the extension, configured without GPL parts.
