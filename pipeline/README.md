# make_vlog.sh — one-command travel vlog

```bash
# 1. put the clips (.mp4/.mov, subfolders such as one per day are fine) and, optionally, one music file
#    (.mp3/.m4a/.wav/.flac) in footage/
# 2. (recommended) write a few lines of trip notes: places, people, what happened
# 3. run
./make_vlog.sh --notes notes.txt
# → runs/<date-time>/output/final.mp4
```

Every vlog gets:

- every cut on a beat of your music (tempo and beat position detected from the audio itself)
- dead air, shaky starts and repeated takes removed; no sentence cut in half
- per-cut colour correction (levels, white balance; warm-lit scenes keep their mood) + a colour look
- music mixed under the natural sound: louder in the montage, ducked under dialogue, bar-aligned looping

…edited in one of two **styles** (`--style`, defined in `pipeline/styles/`):

| | `cinematic` (default) | `classic` |
|---|---|---|
| opening montage | 5–8 shots of ~1.5 s | 7–10 shots of ~1 s |
| pacing | scenery/food/buildings breathe 2.5–4 s, talking kept tight, ~3.3 s average | 3–4 s average, long and short alternating |
| structure | itinerary chapters, each opening wide → medium → tight | three acts, chronological |
| on-screen text | at most one place label per section (names from your notes only) | none |
| sound | J-cuts into each new section, L-cuts letting a line finish over b-roll | straight cuts |
| movement | speed ramps (1× → up to 4× → 1×) on travel shots, music only | none |
| look | film | teal & orange |

The style's taste is written in `pipeline/styles/NAME/brief.md` (what the planner reads) and its numbers in
`style.json`; copy a folder to make your own style.

## Options

| option | effect |
|---|---|
| `--notes FILE` | trip facts for the AI (place names especially; without them it guesses from signage) |
| `--music FILE` | music file to use (default: first audio file in footage/; none → natural sound only) |
| `--style cinematic\|classic` | editing style (default cinematic). A run remembers its style: switching needs `--replan` |
| `--skip-vertical` | leave out clips filmed upright on a phone (default: use them, centred over a blurred copy of themselves; never in the montage or as a section's first shot) |
| `--chapter-cards` | show each section's name on screen as it begins (off by default; works with either style) |
| `--look teal\|film\|clean\|none` | colour look (default: the style's — film for cinematic, teal for classic) |
| `--lut FILE.cube` | your own 3D LUT as the look, copied into the run (`--look custom` reuses it later). It's applied after the per-cut correction, so use a creative LUT made for Rec.709 footage, not a log-to-Rec.709 conversion LUT |
| `--no-beat` | don't lock cuts to the music's beat (the planner's own timing) |
| `--length "3:00–4:00"` | target length (default 4–5 min, shorter when there's little footage) |
| `--review` | stop after the plan and open `runs/NAME/output/review/dashboard.html`; run again with `--run NAME` to render |
| `--run NAME` | run folder; reuse a name to resume after an error or to re-render with other options. A run belongs to one footage folder |
| `--replan` | make a new edit plan for an existing run (analysis is kept; a hand-edited plan is saved as `edit_plan.hand.json` first) |
| `--claude cli\|api` | `cli` (default): your Claude Code login; `api`: the Anthropic API with `ANTHROPIC_API_KEY` (vision on Sonnet 5.5, planning on Opus 5.5; cost logged per run) |
| `--encoder x264\|nvenc` | `x264` (default) or NVIDIA's hardware encoder (about twice as fast) |
| `--vision zai` | use z.ai's free vision model instead of Claude (slow: free tier is often overloaded) |
| `--footage DIR` | take clips from another folder |

Examples:

```bash
./make_vlog.sh --notes notes.txt --review --run japan     # analyse + plan, stop for review
./make_vlog.sh --run japan                                # …then render it
./make_vlog.sh --run japan --look film                    # same edit, warm film look
./make_vlog.sh --run japan --lut ~/luts/kodak.cube        # same edit, your own LUT
./make_vlog.sh --run japan --replan --length "2:00–2:30"  # a shorter cut
```

## Notes

- **Footage is only read**, never modified. Everything is written to `runs/NAME/`.
- **Claude usage**: the vision step (contact sheets of every clip) and the plan run through Claude Code
  in headless mode (`claude -p`) on your account. ~150 clips ≈ 10 vision batches + 1 planning call.
- **Time** for ~150 clips: probe ~5 min, transcription ~10 min (GPU), vision ~10–20 min, render ~4 min.
- Each step is cached per clip; a crash or Ctrl-C loses nothing — rerun with the same `--run`.
- **Footage changes within a run**: new clips are analysed but the existing edit plan won't use them (you get a
  note suggesting `--replan`); removing a clip the plan uses stops the run before rendering.
- Terms (clip, cut, section, montage, edit plan, …) are defined in [GLOSSARY.md](../GLOSSARY.md).
- Needs: ffmpeg, an NVIDIA GPU (CUDA decode + Whisper), `.venv` from `requirements.txt`, the `claude` CLI.
- Music credit: most free music (e.g. Alex-Productions) needs an attribution line in the video description.
- **The app's engine**: `pipeline/engine.py` answers the Vacation Editor app in JSON (Trips, Runs, a queue,
  the API key in the system keychain, progress as JSON lines). `make_vlog.py` and the engine share
  `orchestrate.py`, so the command line and the app make vlogs the same way. See
  [docs/adr/0001](../docs/adr/0001-local-app-godot-ui-python-engine.md).
- `pipeline/` holds the generic scripts; `work/` holds the original Philippines-trip versions.
