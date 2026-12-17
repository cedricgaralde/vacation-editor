#!/usr/bin/env python3
"""One-command travel-vlog pipeline (command line). Put clips (and optionally one music file) in footage/, then
    python pipeline/make_vlog.py            (or ./make_vlog.sh)      → runs/<date-time>/output/final.mp4

Steps: probe → transcribe → vision → clean-up analysis → edit plan → (review) → speech fixes → beat-cut to the
music → style (ramps, J/L-cuts, text) → per-cut colour correction + look → render → music mix.
Every step is cached in the run folder: re-running with the same --run resumes where it stopped.
The footage folder is only ever read.
"""
import argparse, datetime, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import orchestrate, vlog_style

PROJECT = Path(__file__).resolve().parent.parent


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--footage", default=str(PROJECT / "footage"), help="clips folder, subfolders included")
    a.add_argument("--run", default=datetime.datetime.now().strftime("%Y%m%d-%H%M"),
                   help="run folder under runs/; reuse a name to resume / re-render. A run belongs to one footage folder")
    a.add_argument("--notes", help="trip notes file (place names, who's who, what happened). Strongly recommended")
    a.add_argument("--music", help="background music (default: first .mp3/.m4a/.wav/.flac in the footage folder)")
    a.add_argument("--style", default=vlog_style.DEFAULT, choices=vlog_style.names(),
                   help="editing recipe from pipeline/styles/ (a run remembers its style; changing it needs --replan)")
    a.add_argument("--chapter-cards", action="store_true", help="show each section's name on screen as it begins")
    a.add_argument("--skip-vertical", action="store_true", help="leave out clips filmed upright")
    a.add_argument("--look", default="", choices=["", "teal", "film", "clean", "custom", "none"],
                   help="default: the style's; custom: the run's imported --lut")
    a.add_argument("--lut", default="", help="a .cube 3D LUT to use as the look (copied into the run)")
    a.add_argument("--no-beat", action="store_true", help="don't lock cuts to the music's beat")
    a.add_argument("--length", default="", help='target length, e.g. "3:00–4:00" (default: 4–5 min)')
    a.add_argument("--vision", default="claude", choices=["claude", "zai"])
    a.add_argument("--claude", default="cli", choices=["cli", "api"],
                   help="cli: your Claude Code login; api: ANTHROPIC_API_KEY")
    a.add_argument("--encoder", default="x264", choices=["x264", "nvenc"])
    a.add_argument("--review", action="store_true", help="stop after the edit plan; run again with the same --run to render")
    a.add_argument("--replan", action="store_true", help="make a new edit plan (a hand-edited one is backed up first)")
    args = a.parse_args()

    footage = Path(args.footage).resolve()
    run = PROJECT / "runs" / args.run
    # a run belongs to one footage folder: its cached analysis is per clip of that folder
    fp = run / "footage_path"
    if fp.exists() and fp.read_text().strip() != str(footage):
        sys.exit(f"run '{args.run}' was made from {fp.read_text().strip()}, not {footage}\n"
                 "use another --run name for this footage folder")
    # a run remembers its style (runs from before styles existed were classic)
    sf = run / "style"
    was = sf.read_text().strip() if sf.exists() else ("classic" if (run / "edit_plan.json").exists() else "")
    if was and was != args.style and not args.replan:
        sys.exit(f"run '{args.run}' was planned in the {was} style, not {args.style}\n"
                 f"use --style {was} to keep its edit plan, or add --replan to plan it again as {args.style}")
    run.mkdir(parents=True, exist_ok=True)
    fp.write_text(f"{footage}\n")
    sf.write_text(f"{args.style}\n")

    o = orchestrate.Options(style=args.style, look=args.look, lut=args.lut, beat=not args.no_beat, length=args.length,
                            vision=args.vision, claude=args.claude, chapter_cards=args.chapter_cards,
                            skip_vertical=args.skip_vertical, encoder=args.encoder, review=args.review,
                            replan=args.replan, notes=Path(args.notes).read_text() if args.notes else "",
                            music=str(Path(args.music).resolve()) if args.music else "")
    try:
        res = orchestrate.run(run, footage, o)
    except orchestrate.StepFailed as e:
        print(f"\n✗ {e.step}: {e}", file=sys.stderr)
        if e.tail:
            print(e.tail, file=sys.stderr)
        sys.exit(1)
    if res["state"] == "review":
        print(f"\nEdit {res['plan']} if you like, then run again with: --run {args.run}")


if __name__ == "__main__":
    main()
