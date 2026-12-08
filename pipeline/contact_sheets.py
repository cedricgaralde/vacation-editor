#!/usr/bin/env python3
"""Tile each usable clip's keyframes into labelled contact sheets for Claude's own vision pass.
Writes analysis/raw/<stem>/sheet_<k>.jpg and analysis/claude_vision_jobs.json."""
import os
import json
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(os.environ["VLOG_RUN"])          # run folder: analysis/, plans, output/
RAW = ROOT / "analysis" / "raw"
TW, TH, COLS, PER = 512, 288, 3, 12
font = ImageFont.truetype(str(Path(__file__).resolve().parent / "fonts" / "NotoSans-Bold.ttf"), 26)

jobs = []
for d in sorted(RAW.iterdir()):
    mp = d / "meta.json"
    if not mp.exists():
        continue
    m = json.loads(mp.read_text())
    if not m.get("frames") or m["duration"] < 1.5 or (m.get("orientation") == "portrait" and os.environ.get("VLOG_SKIP_VERTICAL") == "1"):
        continue
    frames = m["frames"]
    sheets = []
    for k in range(0, len(frames), PER):
        part = frames[k:k + PER]
        rows = (len(part) + COLS - 1) // COLS
        sheet = Image.new("RGB", (COLS * TW, rows * TH), (20, 20, 20))
        dr = ImageDraw.Draw(sheet)
        for i, f in enumerate(part):
            im = Image.open(ROOT / f["path"]).convert("RGB")
            im.thumbnail((TW, TH))
            x, y = (i % COLS) * TW, (i // COLS) * TH
            sheet.paste(im, (x + (TW - im.width) // 2, y + (TH - im.height) // 2))
            label = f"t={f['time']}s"
            dr.rectangle([x + 6, y + 6, x + 20 + dr.textlength(label, font=font), y + 42], fill=(0, 0, 0))
            dr.text((x + 12, y + 8), label, font=font, fill=(255, 230, 0))
        out = d / f"sheet_{k // PER}.jpg"
        sheet.save(out, quality=85)
        sheets.append(str(out))
    jobs.append({"clip": d.name, "duration": m["duration"], "times": [f["time"] for f in frames], "sheets": sheets})

(ROOT / "analysis" / "claude_vision_jobs.json").write_text(json.dumps(jobs, indent=1))
print(f"{len(jobs)} clips, {sum(len(j['sheets']) for j in jobs)} sheets, {sum(len(j['times']) for j in jobs)} frames")
