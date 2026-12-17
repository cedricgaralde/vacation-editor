#!/usr/bin/env python3
"""Colour grade: per-cut correction (levels + white balance, measured over the cut) + a creative look
(3D LUT, .cube). Everything is expressed as ffmpeg filters so previews match the render exactly.
Footage is only read.

usage:
  grade.py luts                                   write work/luts/*.cube
  grade.py measure PLAN.json OUT.json             correction params for every cut
  grade.py sheet PLAN.json SCENES OUT.jpg         before/after sheet; SCENES like 1.5,2.4,...
"""
import os
import json, subprocess, sys
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont
sys.path.insert(0, str(Path(__file__).resolve().parent))
import runtime

ROOT = Path(os.environ["VLOG_RUN"])          # run folder: analysis/, plans, output/
FOOTAGE = Path(os.environ["VLOG_FOOTAGE"])   # read-only
LUTS = ROOT / "luts"
LOOKS = {"clean": "Clean & bright", "film": "Warm film", "teal": "Teal & orange"}
CUSTOM = ROOT / "custom_look.cube"          # Look "custom": a 3D LUT the user imported (orchestrate.import_lut)
TO_RGB = "scale={w}:{h}:flags=lanczos:in_color_matrix=bt709:in_range=tv,format=gbrp16le"


# ---------- looks (operate on Rec.709 gamma-encoded RGB, 0..1) ----------
def luma(x):
    return x[..., 0] * 0.2126 + x[..., 1] * 0.7152 + x[..., 2] * 0.0722


def s_curve(x, c):
    return x - c * np.sin(2 * np.pi * x) / (2 * np.pi)


def skin_weight(x):
    """~1 for skin-ish hues (orange, moderately saturated), 0 elsewhere"""
    r, g, b = x[..., 0], x[..., 1], x[..., 2]
    mx, mn = x.max(-1), x.min(-1)
    sat = (mx - mn) / (mx + 1e-6)
    skin = (r > g) & (g > b) & (sat > 0.12) & (sat < 0.65) & (mx > 0.2)
    return skin.astype(float)


def saturate(x, amount, vib=0.0, protect_skin=True):
    l = luma(x)[..., None]
    sat = (x.max(-1) - x.min(-1))[..., None]
    k = amount + vib * (1 - np.clip(sat * 2, 0, 1))
    if protect_skin:
        k = 1 + (k - 1) * (1 - 0.6 * skin_weight(x)[..., None])
    return l + (x - l) * k


def look(name, x):
    l = luma(x)[..., None]
    if name == "clean":
        y = np.clip(x, 0, 1) ** 0.88                     # open up the mids
        y = s_curve(y, 0.16)
        y = y * (1 + 4 * l * (1 - l) * np.array([0.0, 0.01, 0.0]))   # a breath of fresh green
        y = saturate(y, 1.10, vib=0.40)
    elif name == "film":
        y = s_curve(x, 0.15)
        mid = 4 * l * (1 - l)
        y = y * (1 + mid * np.array([0.07, 0.02, -0.09]))       # warm midtones
        y = y + (l ** 2) * np.array([0.03, 0.01, -0.03])         # creamy highlights
        y = saturate(y, 0.88)
        y = 0.05 + y * (0.95 - 0.05)                             # faded blacks, soft whites
    elif name == "teal":
        y = s_curve(x, 0.20)
        y = y + ((1 - l) ** 2) * np.array([-0.04, 0.02, 0.06])    # teal shadows
        y = y + (l ** 2) * np.array([0.05, 0.015, -0.05])         # warm highlights
        y = saturate(y, 1.02, vib=0.25)
    return np.clip(y, 0, 1)


def write_luts(n=33):
    LUTS.mkdir(parents=True, exist_ok=True)
    g = np.linspace(0, 1, n)
    b, gg, r = np.meshgrid(g, g, g, indexing="ij")              # .cube: red varies fastest
    grid = np.stack([r, gg, b], -1).reshape(-1, 3)
    for k in LOOKS:
        out = look(k, grid)
        p = LUTS / f"{k}.cube"
        with open(p, "w") as f:
            f.write(f'TITLE "{LOOKS[k]}"\nLUT_3D_SIZE {n}\n')
            f.writelines(f"{a:.6f} {b_:.6f} {c:.6f}\n" for a, b_, c in out)
    return [LUTS / f"{k}.cube" for k in LOOKS]


# ---------- per-cut correction ----------
def frames_rgb(src, start, end, k=5, w=480, h=270):
    """k frames across [start, end] as float RGB (10-bit source -> 16-bit RGB)"""
    out = []
    for t in np.linspace(start + 0.1, end - 0.1, k):
        r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(src), "-frames:v", "1",
                            "-vf", TO_RGB.format(w=w, h=h), "-f", "rawvideo", "-pix_fmt", "rgb48le", "-"],
                           capture_output=True)
        a = np.frombuffer(r.stdout, np.uint16)
        if a.size == w * h * 3:
            out.append(a.reshape(h, w, 3).astype(np.float32) / 65535)
    return np.concatenate([f.reshape(-1, 3) for f in out])


def measure(src, start, end):
    px = frames_rgb(src, start, end)
    l = luma(px)
    bk = float(np.clip(np.percentile(l, 0.5) - 0.01, 0, 0.12))       # lifted blacks -> black
    wt = float(np.percentile(l, 99.7))
    mean = float(l.mean())
    night = mean < 0.22
    wt = max(wt, 0.80 if not night else 0.70)                         # don't over-stretch dim scenes
    # white balance: grey-world on near-neutral midtones, partial strength, clamped
    sat = (px.max(1) - px.min(1)) / (px.max(1) + 1e-6)
    m = (l > 0.15) & (l < 0.85) & (sat < 0.25)
    if m.sum() < 500:
        m = (l > 0.1) & (l < 0.9)
    avg = px[m].mean(0)
    gains = avg.mean() / avg
    warm_lit = avg[0] / avg[2] > 1.12                                  # lanterns, tungsten, Christmas lights
    strength = 0.2 if (night or warm_lit) else 0.6                    # keep the mood of warm light
    gains = np.clip(1 + (gains - 1) * strength, 0.9, 1.1)
    gains = gains / gains[1]
    return {"black": round(bk, 4), "white": round(wt, 4), "gains": [round(float(x), 4) for x in gains],
            "mean": round(mean, 3), "night": night, "warm_lit": bool(warm_lit)}


def correction_filter(p):
    """levels + WB as one colorlevels: out_c = g_c*(in - bk)/(wt - bk)"""
    bk, wt, g = p["black"], p["white"], p["gains"]
    gmax = max(g)
    imax = bk + (wt - bk) / gmax
    o = [x / gmax for x in g]
    return (f"colorlevels=rimin={bk:.4f}:gimin={bk:.4f}:bimin={bk:.4f}:"
            f"rimax={imax:.4f}:gimax={imax:.4f}:bimax={imax:.4f}:"
            f"romax={o[0]:.4f}:gomax={o[1]:.4f}:bomax={o[2]:.4f}")


def lut_file(look_name):
    return CUSTOM if look_name == "custom" else LUTS / f"{look_name}.cube"


def grade_chain(p, look_name=None):
    f = correction_filter(p)
    if look_name:
        f += f",lut3d=file={runtime.filter_path(lut_file(look_name))}:interp=tetrahedral"
    return f


def cuts(plan):
    return [c for s in plan["structure"] for c in s["clips"]]


# ---------- sheet ----------
def sheet(plan_p, scenes, out):
    write_luts()
    plan = json.loads(Path(plan_p).read_text())
    secs = plan["structure"]
    W, H, PAD, LBL = 384, 216, 6, 30
    cols = [("Original", None, False), ("Corrected", None, True)] + [(LOOKS[k], k, True) for k in LOOKS]
    if CUSTOM.exists():
        cols.append(("Custom LUT", "custom", True))
    rows = []
    for sc in scenes:
        si, ci = map(int, sc.split("."))
        c = secs[si]["clips"][ci]
        src = FOOTAGE / c["file"]
        p = measure(src, c["start"], c["end"])
        t = (c["start"] + c["end"]) / 2
        tiles = []
        for _, lk, corr in cols:
            vf = TO_RGB.format(w=W, h=H)
            if corr:
                vf += "," + grade_chain(p, lk)
            vf += ",format=rgb24"
            r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(src), "-frames:v", "1",
                                "-vf", vf, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True)
            tiles.append(Image.frombytes("RGB", (W, H), r.stdout))
        rows.append((secs[si]["section"].split("—")[0].strip(), tiles, p))
        print(f"{sc} {c['file'][4:23]} {p}", flush=True)
    img = Image.new("RGB", (len(cols) * (W + PAD) + PAD, LBL + len(rows) * (H + PAD) + PAD), (18, 18, 18))
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(str(Path(__file__).resolve().parent / "fonts" / "NotoSans-Bold.ttf"), 20)
    fs = ImageFont.truetype(str(Path(__file__).resolve().parent / "fonts" / "NotoSans-Regular.ttf"), 15)
    for j, (name, _, _) in enumerate(cols):
        d.text((PAD + j * (W + PAD) + 8, 4), name, font=f, fill=(235, 235, 235))
    for i, (name, tiles, p) in enumerate(rows):
        y = LBL + i * (H + PAD)
        for j, t in enumerate(tiles):
            img.paste(t, (PAD + j * (W + PAD), y))
        d.text((PAD + 8, y + H - 24), name, font=fs, fill=(255, 255, 255), stroke_width=2, stroke_fill=(0, 0, 0))
    img.save(out, quality=92)
    print(out)


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "luts":
        print(write_luts())
    elif cmd == "measure":
        plan = json.loads(Path(sys.argv[2]).read_text())
        res = [measure(FOOTAGE / c["file"], c["start"], c["end"]) for c in cuts(plan)]
        Path(sys.argv[3]).write_text(json.dumps(res, indent=1))
        print(len(res), "cuts measured")
    elif cmd == "sheet":
        sheet(sys.argv[2], sys.argv[3].split(","), sys.argv[4])
