# Vacation Editor (app)

The desktop UI, made with **Godot 4.7.2** (GDScript). It does no work itself: every action is a command to the
Python engine in `../pipeline/engine.py`, which answers in JSON. See
[docs/adr/0001](../docs/adr/0001-local-app-godot-ui-python-engine.md) for why it's built this way.

## Run it (development)

```bash
uv venv .venv --python 3.12 && uv pip install --python .venv/bin/python -r pipeline/requirements.txt   # once
godot --path app
```

The app finds the engine next to it (`../.venv` and `../pipeline/engine.py`); an installed app sets
`VACATION_EDITOR_PYTHON` and `VACATION_EDITOR_ENGINE` instead. Its data lives in the system's app-data folder
(`~/.local/share/vacation-editor` on Linux); set `VACATION_EDITOR_DATA` to use another one, e.g. for testing.
Closing the window doesn't stop a vlog that's being made: the engine's worker keeps going in the background.

## Screens (v1)

- **Trips**: add a folder of clips (it stays where it is and is only read); notes, music, missing/moved footage.
- **Vlogs** per trip: a new vlog (style, look, length, options, Claude cost estimate), live progress, cancel,
  render / new plan after review, play, show in folder, try again.
- **Settings**: Claude through an API key (kept in the system keychain) or Claude Code; encoder; output folder.
- A first-launch note on what leaves the computer (only what Claude needs, sent to Anthropic).

Coming next: the review screen (the edit plan with thumbnails), in-app playback, installers.

## Screenshots without a person at the screen

```bash
godot --path app -- --screenshot=/tmp/main.png [--open=new|settings|privacy]
```
