#!/usr/bin/env bash
# One-command travel-vlog pipeline: put clips (and optionally one music file) in footage/, then run
#   ./make_vlog.sh                     → runs/<date-time>/output/final.mp4
#
# Steps: probe → transcribe → vision → clean-up analysis → edit plan → (review pages) → speech fixes
#        → beat-cut to the music → per-cut colour correction + look → render → music mix
# Every step is cached in the run folder: re-running with the same --run resumes where it stopped.
# The footage folder is only ever read.
#
# Options:
#   --footage DIR     clips folder, subfolders included (default: footage/ next to this script)
#   --run NAME        run folder under runs/ (default: date-time). Reuse a name to resume / re-render.
#                     A run belongs to one footage folder; reusing it with a different --footage is refused.
#   --notes FILE      trip notes for the AI (place names, who's who, what happened). Strongly recommended.
#   --music FILE      background music (default: the first .mp3/.m4a/.wav/.flac in footage/; none → no music)
#   --style NAME      editing recipe from pipeline/styles/: cinematic (default) | classic
#                     A run remembers its style; changing it needs --replan.
#   --chapter-cards   show each section's name on screen as it begins (off by default, any style)
#   --skip-vertical   leave out clips filmed upright (default: use them, centred over a blurred copy)
#   --look NAME       teal | film | clean | none (default: the style's; cinematic → film, classic → teal)
#   --no-beat         classic edit (3–4 s cuts) instead of cutting on the music's beats
#   --length "A–B"    target length, e.g. "3:00–4:00" (default: 4–5 min, shorter for little footage)
#   --vision NAME     claude (default; Claude Code headless) | zai (z.ai glm-4.6v-flash, key in ~/.config/zai_api_key)
#   --review          stop after the edit plan + review dashboard; run again with the same --run to render
#   --replan          make a new edit plan for this run (keeps the analysis); a hand-edited plan is backed up first
set -euo pipefail

PROJECT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FOOTAGE="$PROJECT/footage"
PIPE="$PROJECT/pipeline"
PY="$PROJECT/.venv/bin/python"
SKILL="$PROJECT/ai-video-editing-skill/scripts"

RUN_NAME="$(date +%Y%m%d-%H%M)"; NOTES=""; MUSIC=""; LOOK=""; STYLE="cinematic"; BEAT=1; LENGTH=""; VISION="claude"
REVIEW=0; REPLAN=0; CARDS=0; SKIPV=0
while [ $# -gt 0 ]; do
  case "$1" in
    --footage) FOOTAGE="$(realpath "$2")"; shift 2;;
    --run) RUN_NAME="$2"; shift 2;;
    --notes) NOTES="$(realpath "$2")"; shift 2;;
    --music) MUSIC="$(realpath "$2")"; shift 2;;
    --look) LOOK="$2"; shift 2;;
    --style) STYLE="$2"; shift 2;;
    --chapter-cards) CARDS=1; shift;;
    --skip-vertical) SKIPV=1; shift;;
    --no-beat) BEAT=0; shift;;
    --length) LENGTH="$2"; shift 2;;
    --vision) VISION="$2"; shift 2;;
    --review) REVIEW=1; shift;;
    --replan) REPLAN=1; shift;;
    -h|--help) sed -n '2,/^set /p' "$0" | grep '^#'; exit 0;;
    *) echo "unknown option: $1 (see --help)"; exit 1;;
  esac
done

FOOTAGE="$(realpath "$FOOTAGE")"
RUN="$PROJECT/runs/$RUN_NAME"
# a run belongs to one footage folder: its cached analysis is per clip of that folder
if [ -s "$RUN/footage_path" ] && [ "$(cat "$RUN/footage_path")" != "$FOOTAGE" ]; then
  echo "run '$RUN_NAME' was made from $(cat "$RUN/footage_path"), not $FOOTAGE"
  echo "use another --run name for this footage folder"; exit 1
fi
mkdir -p "$RUN/analysis/raw" "$RUN/output"
printf '%s\n' "$FOOTAGE" > "$RUN/footage_path"
# a run remembers its style: the edit plan was made for it (runs from before styles existed were classic)
[ -f "$PIPE/styles/$STYLE/style.json" ] || { echo "--style must be one of: $(ls "$PIPE/styles" | tr '\n' ' ')"; exit 1; }
RUN_STYLE="$(cat "$RUN/style" 2>/dev/null || true)"
[ -z "$RUN_STYLE" ] && [ -s "$RUN/edit_plan.json" ] && RUN_STYLE="classic"
if [ -n "$RUN_STYLE" ] && [ "$RUN_STYLE" != "$STYLE" ] && [ $REPLAN = 0 ]; then
  echo "run '$RUN_NAME' was planned in the $RUN_STYLE style, not $STYLE"
  echo "use --style $RUN_STYLE to keep its edit plan, or add --replan to plan it again as $STYLE"; exit 1
fi
printf '%s\n' "$STYLE" > "$RUN/style"
export VLOG_RUN="$RUN" VLOG_FOOTAGE="$FOOTAGE" VLOG_VISION="$VISION" VLOG_STYLE="$STYLE" VLOG_CHAPTER_CARDS="$CARDS" VLOG_SKIP_VERTICAL="$SKIPV"
export VLOG_NOTES_TEXT=""
[ -n "$NOTES" ] && VLOG_NOTES_TEXT="$(cat "$NOTES")"
LOG="$RUN/make_vlog.log"
exec > >(tee -a "$LOG") 2>&1
step() { echo; echo "━━ $* ($(date +%T))"; }

# ---------- checks ----------
for t in ffmpeg ffprobe; do command -v $t >/dev/null || { echo "missing $t"; exit 1; }; done
[ -x "$PY" ] || { echo "no venv: uv venv .venv --python 3.12 && uv pip install --python .venv/bin/python -r pipeline/requirements.txt"; exit 1; }
command -v claude >/dev/null || { echo "the 'claude' CLI (Claude Code) is needed for planning"; exit 1; }
[ -z "$LOOK" ] && LOOK="$("$PY" -I "$PIPE/vlog_style.py" "$STYLE" default_look)"
case "$LOOK" in teal|film|clean|none) ;; *) echo "--look must be teal|film|clean|none"; exit 1;; esac
case "$VISION" in claude|zai) ;; *) echo "--vision must be claude|zai"; exit 1;; esac
NVID=$(find -L "$FOOTAGE" -type f \( -iname '*.mp4' -o -iname '*.mov' \) -not -path '*/.*' | wc -l)
[ "$NVID" -gt 0 ] || { echo "no .mp4/.mov clips in $FOOTAGE"; exit 1; }
if [ -z "$MUSIC" ]; then
  MUSIC="$(find "$FOOTAGE" -maxdepth 1 -xtype f \( -iname '*.mp3' -o -iname '*.m4a' -o -iname '*.wav' -o -iname '*.flac' \) | sort | head -1)"
fi
echo "run: $RUN"
echo "footage: $NVID clips | style: $STYLE$([ $CARDS = 1 ] && echo ' + chapter cards') | music: ${MUSIC:-none} | look: $LOOK | beat cut: $([ $BEAT = 1 ] && [ -n "$MUSIC" ] && echo yes || echo no) | vision: $VISION"
[ -n "$NOTES" ] && echo "notes: $NOTES"

# ---------- 1. analysis ----------
step "1/8 probe clips (metadata, audio, keyframes, camera motion)"
"$PY" -I "$PIPE/stage1_probe.py"

step "2/8 transcribe speech (faster-whisper large-v3)"
"$PY" -I "$PIPE/stage3_transcribe.py"

step "3/8 vision ($VISION)"
if [ "$VISION" = claude ]; then
  "$PY" -I "$PIPE/contact_sheets.py"
  "$PY" -I "$PIPE/claude_vision.py"
else
  [ -s "$HOME/.config/zai_api_key" ] || { echo "z.ai key missing: put it in ~/.config/zai_api_key (chmod 600)"; exit 1; }
  for pass in $(seq 1 60); do
    ZAI_API_KEY="$(tr -d '[:space:]' < "$HOME/.config/zai_api_key")" "$PY" -I "$PIPE/stage3_vision.py" | grep -v ": cached" || true
    left=$("$PY" -I -c "
import json,glob,os
n=0
for p in glob.glob(os.environ['VLOG_RUN']+'/analysis/raw/*/meta.json'):
    m=json.load(open(p))
    if m.get('frames') and m['duration']>=1.5 and (m.get('orientation')!='portrait' or os.environ.get('VLOG_SKIP_VERTICAL')=='1') and not os.path.exists(p.replace('meta.json','vision.json')): n+=1
print(n)")
    [ "$left" = 0 ] && break
    echo "z.ai: $left clips left (free tier is often overloaded), retrying in 60 s"; sleep 60
  done
fi

step "4/8 clean-up analysis (shaky starts, dead air, repeated takes)"
"$PY" -I "$PIPE/stage35_preprocess.py" --vision "$VISION"
"$PY" -I "$PIPE/export_plan_input.py" "$VISION"

# ---------- 2. plan ----------
PLAN="$RUN/edit_plan.json"
if [ $REPLAN = 1 ] && [ -s "$PLAN" ]; then
  # keep a person's edits: back up the plan unless it is still exactly what the planner wrote
  if ! cmp -s "$PLAN" "$RUN/edit_plan.planner.json"; then
    HAND="$RUN/edit_plan.hand.json"
    [ -e "$HAND" ] && HAND="$RUN/edit_plan.hand-$(date +%Y%m%d-%H%M%S).json"
    cp "$PLAN" "$HAND"; echo "edit plan was changed by hand: saved as $HAND"
  fi
  rm -f "$PLAN" "$RUN/edit_plan.planner.json" "$RUN/edit_plan.footage.json" "$RUN"/edit_plan_*.json
fi
step "5/8 edit plan (Claude, from the analysis text)"
if [ -s "$PLAN" ]; then
  echo "using existing $PLAN (--replan to make a new one)"
  "$PY" -I "$PIPE/plan_footage.py" check "$PLAN"         # a clip it uses was removed → stop here
  "$PY" -I "$PIPE/check_plan.py" "$PLAN" "$VISION" > "$RUN/check_plan.txt" \
    || { cat "$RUN/check_plan.txt"; echo "the edit plan has errors (see above): fix them or use --replan"; exit 1; }
  head -4 "$RUN/check_plan.txt"
else
  "$PY" -I "$PIPE/claude_plan.py" "$VISION" "$PLAN" ${LENGTH:+--length "$LENGTH"}
  "$PY" -I "$PIPE/plan_footage.py" record "$PLAN"
fi

if [ -f "$SKILL/gen_dashboard.py" ]; then
  REV="$RUN/output/review"; mkdir -p "$REV"
  # the storyboard shows each cut's role, J/L-cuts, speed ramps and every on-screen text before anything renders
  "$PY" -I "$PIPE/apply_style.py" "$PLAN" "$REV/plan_review.json" --review > "$REV/style.txt" || cat "$REV/style.txt"
  "$PY" -I "$SKILL/gen_dashboard.py" --analysis "$RUN/analysis/clip_analysis_$VISION.json" --plan "$REV/plan_review.json" \
      --footage "$FOOTAGE" --out "$REV/dashboard_tmp" >/dev/null 2>&1 && {
    rm -rf "$REV/thumbnails"; mv "$REV/dashboard_tmp/thumbnails" "$REV/" 2>/dev/null || true
    mv "$REV/dashboard_tmp/dashboard.html" "$REV/dashboard.html"; rm -rf "$REV/dashboard_tmp"; } || true
  "$PY" -I "$SKILL/gen_storyboard.py" --plan "$REV/plan_review.json" --footage "$FOOTAGE" --out "$REV/storyboard" >/dev/null 2>&1 || true
  [ -f "$REV/dashboard.html" ] && [ -f "$REV/storyboard/index.html" ] && "$PY" -I "$PIPE/translate_review.py" "$REV" >/dev/null || true
  tail -1 "$REV/style.txt"
  echo "review pages: $REV/dashboard.html, $REV/storyboard/index.html"
fi
if [ $REVIEW = 1 ]; then
  echo; echo "Stopped for review. Edit $PLAN if you like, then run again with: --run $RUN_NAME"
  exit 0
fi

# ---------- 3. build the render plan ----------
step "6/8 speech-safe cuts, beat grid, style ($STYLE), grade"
"$PY" -I "$PIPE/render.py" "$PLAN" --fix-only            # → edit_plan_fixed.json
FIXED="$RUN/edit_plan_fixed.json"
if [ $BEAT = 1 ] && [ -n "$MUSIC" ]; then
  read -r BPM FIRST SCORE < <("$PY" -I "$PIPE/mix_bgm.py" --detect "$MUSIC")
  echo "music: $BPM BPM, first beat at ${FIRST}s (fit $SCORE)"
  BEATLEN=$("$PY" -I -c "print(60/$BPM)")
  "$PY" -I "$PIPE/build_beat_plan.py" "$FIXED" "$RUN/edit_plan_beat.json" --beat "$BEATLEN"
  RPLAN="$RUN/edit_plan_beat.json"; MIXOPT=(--bpm "$BPM" --offset "$FIRST")
else
  "$PY" -I -c "
import json,sys
p=json.load(open(sys.argv[1])); p['speech_fixed']=True
json.dump(p,open(sys.argv[2],'w'),ensure_ascii=False,indent=2)" "$FIXED" "$RUN/edit_plan_render.json"
  RPLAN="$RUN/edit_plan_render.json"; MIXOPT=(--bpm auto --offset 0)
fi
"$PY" -I "$PIPE/apply_style.py" "$RPLAN" "${RPLAN%.json}_styled.json"    # ramps, J/L-cuts, on-screen text
RPLAN="${RPLAN%.json}_styled.json"
if [ "$LOOK" != none ]; then
  "$PY" -I "$PIPE/make_graded_plan.py" "$RPLAN" "${RPLAN%.json}_graded.json" "$LOOK"
  RPLAN="${RPLAN%.json}_graded.json"
fi

# ---------- 4. render ----------
step "7/8 render (one encode per cut, frame-exact)"
"$PY" -I "$PIPE/render.py" "$RPLAN" --out final_nobgm.mp4

step "8/8 music"
if [ -n "$MUSIC" ]; then
  "$PY" -I "$PIPE/mix_bgm.py" "${RPLAN%.json}_fixed.json" "$RUN/output/final_nobgm.mp4" "$MUSIC" "$RUN/output/final.mp4" "${MIXOPT[@]}"
else
  cp "$RUN/output/final_nobgm.mp4" "$RUN/output/final.mp4"; echo "no music file → final.mp4 has the natural sound only"
fi
[ "$LOOK" != none ] && cp "$RUN/luts/$LOOK.cube" "$RUN/output/look_$LOOK.cube"

# ---------- summary ----------
F="$RUN/output/final.mp4"
VD=$(ffprobe -v error -select_streams v:0 -show_entries stream=duration -of csv=p=0 "$F")
AD=$(ffprobe -v error -select_streams a:0 -show_entries stream=duration -of csv=p=0 "$F")
LU=$(ffmpeg -nostats -i "$F" -vn -af ebur128=peak=true -f null - 2>&1 | grep -E "^\s+(I|Peak):" | tr -s ' ' | tr '\n' ' ')
rm -rf "$RUN/output/build"            # per-cut pieces, not needed once final.mp4 is verified
echo; echo "✔ $F"
echo "  video ${VD}s, audio ${AD}s,${LU}  size $(du -h "$F" | cut -f1)"
