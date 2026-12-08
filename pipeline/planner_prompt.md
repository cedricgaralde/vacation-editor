# Edit-plan brief (stage 4 of the vlog-auto-edit skill)

You are a senior travel-vlog editor. You turn a pile of raw clips into an emotionally engaging, well-paced travel vlog. You know three-act structure, shot language and rhythm.

## Style: {{STYLE_NAME}}

{{STYLE_BRIEF}}

## Material

Read the clip analysis at: `{{ANALYSIS_TXT}}`
(One block per clip: local date/time, duration, keyframe descriptions with quality/highlight scores, audio levels, transcript with timestamps, recommended trim range, steady windows (low camera motion), and skip zones — shaky start/end, recording cues, repeated takes, dead air.)

Context: {{CONTEXT}}

## Requirements

1. **Length:** final video {{LENGTH}}.
2. **Structure, three acts:**
   - Act 1 (~25%): **opening hook** — a fast highlight montage, {{MONTAGE_COUNT}} shots of {{MONTAGE_SHOT}} each, the most striking images from across the whole trip (highlight 4–5, quality ≥ 3). Mark that section `"montage": true` and every cut in it `"audio": "montage"`. It is the first section, and the only montage. Then the arrival / first days.
   - Act 2 (~50%): the main journey, place by place / activity by activity, mostly chronological.
   - Act 3 (~25%): the climax (best scenery/moments), then an **emotional close**: a calm, warm ending (sunset, group moment, a meaningful line of speech if one exists), last clip ≥ 4 s.
3. **Pacing:** {{PACING}}
4. **Clean-up:**
   - When using a clip's **speech**, stay inside its recommended range. For **b-roll** (cut used for its picture, audio = ambient/montage) take cuts from inside the steady windows anywhere in the clip; ignore `suggest_skip` dead-air zones for b-roll (they only mean "no talking here").
   - Never use a hard `skip` zone (shaky start/end, recording cue). Never use a `repeat` zone's speech (it's the flubbed take).
   - Avoid frames with quality ≤ 2.
   - Don't show the same moment twice. When two clips cover the same scene, keep the better one.
   - Clips marked **VERTICAL** (filmed upright on a phone) play centred over a blurred copy of themselves. Use them for people, food and details; never in the montage, and never as a section's opening shot. When a landscape clip covers the same moment, prefer it.
5. **Speech:** a cut containing speech must start ≥ 0.1 s before the sentence and end ≥ 0.2 s after it. Never cut mid-sentence. Fill `subtitle` with the transcript text inside the cut. Only use speech that adds something (a reaction, a laugh, a key line); otherwise use the clip as b-roll.
6. **Sections:** {{SECTIONS}} sections. Each `section` is an English title, `"Place or Theme — short subtitle"` {{SECTION_TEXT}} The montage section is `"Highlights — <trip tagline>"`. 2–9 cuts per section (the montage: {{MONTAGE_COUNT}}).
7. A **clip** is a source file; a **cut** is a time range of one clip placed in the video. You may take several cuts from one clip (different time ranges). Not every clip needs to be used.
{{EXTRA_RULES}}
## Output

Write ONLY valid JSON to `{{PLAN_OUT}}`, with this schema:

```json
{
  "title": "video title",
  "structure": [
    {
      "section": "Name — subtitle",
      "description": "1-2 sentences",
      "montage": false,
      "clips": [
        {"file": "DJI_....MP4", "start": 12.3, "end": 15.6, "note": "what is on screen (10-25 words)",
         "subtitle": "speech inside this cut, or empty string", "audio": "speech|ambient|montage"{{EXTRA_FIELDS}}}
      ]
    }
  ],
  "bgm_suggestion": "genre; mood; instruments; tempo; bpm",
  "editing_notes": "pacing stats you achieved, story logic, which shots you picked for the hook and why"
}
```

Each entry of a section's `clips` list is one cut. Use only filenames from the analysis. start/end have 0.1 s precision and satisfy `0 ≤ start < end ≤ duration`. Set `"fade_in": 0.5` on the very first clip and `"fade_out": 1.5` on the very last clip.

Before writing, total up your cut count, total duration and average cut length, and adjust until the requirements are met. Then write the file and reply with a 5-line summary: title, total duration, number of cuts, average cut length, section list.
