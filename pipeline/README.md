# make_vlog.sh — one-command travel vlog

```bash
# 1. put the clips (.mp4/.mov) and, optionally, one music file (.mp3/.m4a/.wav/.flac) in footage/
# 2. (recommended) write a few lines of trip notes: places, people, what happened
# 3. run
./make_vlog.sh --notes notes.txt
# → runs/<date-time>/output/final.mp4
```

What you get (same recipe as final4 of the Philippines trip):

- an opening montage of 7–10 short highlight shots, then the trip in three acts, ~3 s per cut
- every cut on a beat of your music (tempo and beat position detected from the audio itself)
- dead air, shaky starts and repeated takes removed; no sentence cut in half
- per-cut colour correction (levels, white balance; warm-lit scenes keep their mood) + the teal & orange look
- music mixed under the natural sound: louder in the montage, ducked under dialogue, bar-aligned looping
- no on-screen text

## Options

| option | effect |
|---|---|
| `--notes FILE` | trip facts for the AI (place names especially; without them it guesses from signage) |
| `--music FILE` | music file to use (default: first audio file in footage/; none → natural sound only) |
| `--look teal\|film\|clean\|none` | colour look (default teal) |
| `--no-beat` | classic 3–4 s pacing instead of cutting on the beat |
| `--length "3:00–4:00"` | target length (default 4–5 min, shorter when there's little footage) |
| `--review` | stop after the plan and open `runs/NAME/output/review/dashboard.html`; run again with `--run NAME` to render |
| `--run NAME` | run folder; reuse a name to resume after an error or to re-render with other options. A run belongs to one footage folder |
| `--replan` | make a new edit plan for an existing run (analysis is kept; a hand-edited plan is saved as `edit_plan.hand.json` first) |
| `--vision zai` | use z.ai's free vision model instead of Claude (slow: free tier is often overloaded) |
| `--footage DIR` | take clips from another folder |

Examples:

```bash
./make_vlog.sh --notes notes.txt --review --run japan     # analyse + plan, stop for review
./make_vlog.sh --run japan                                # …then render it
./make_vlog.sh --run japan --look film                    # same edit, warm film look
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
- `pipeline/` holds the generic scripts; `work/` holds the original Philippines-trip versions.
