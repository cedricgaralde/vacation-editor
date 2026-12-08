"""On-screen text for styles that have it: the Chapter Card (a Section's name as it begins) and the Lower Third
(a small place label inside a Section). Both are full-frame transparent PNGs, composited by render.py with a
short fade and a few pixels of upward slide. Clean editorial sans-serif, bottom left, soft shadow, no boxes."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1920, 1080
FONTS = str(Path(__file__).resolve().parent / "fonts") + "/"   # bundled Noto Sans (OFL)
X = 120                                    # left margin, shared by both, so they line up


def _font(name, size):
    return ImageFont.truetype(FONTS + name, size)


def _spaced(d, xy, text, font, fill, tracking):
    """draw text with extra letter spacing (editorial feel)"""
    x, y = xy
    for ch in text:
        d.text((x, y), ch, font=font, fill=fill)
        x += d.textlength(ch, font=font) + tracking
    return x


def _compose(draw_fn):
    """draw once as a soft shadow, once in white"""
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw_fn(ImageDraw.Draw(shadow), (0, 0, 0, 150), 2)
    shadow = shadow.filter(ImageFilter.GaussianBlur(10))
    img = Image.alpha_composite(Image.new("RGBA", (W, H), (0, 0, 0, 0)), shadow)
    draw_fn(ImageDraw.Draw(img), None, 0)
    return img


def chapter_card(title, subtitle, path):
    """"Burnham Lake — Swan boat captains": title in medium weight, subtitle light, thin rule above"""
    ft, fs = _font("NotoSans-Medium.ttf", 66), _font("NotoSans-Light.ttf", 34)
    y = H - 250

    def draw(d, shade, off):
        white = shade or (255, 255, 255, 240)
        d.rectangle((X + off, y - 28 + off, X + 56 + off, y - 25 + off), fill=shade or (255, 255, 255, 200))
        _spaced(d, (X + off, y + off), title.upper(), ft, white, 6)
        if subtitle:
            _spaced(d, (X + off, y + 92 + off), subtitle, fs, shade or (255, 255, 255, 215), 1)

    _compose(draw).save(path)


def lower_third(text, path):
    """small place label: thin vertical rule + the name"""
    f = _font("NotoSans-Medium.ttf", 34)
    y = H - 170

    def draw(d, shade, off):
        d.rectangle((X + off, y + 4 + off, X + 3 + off, y + 44 + off), fill=shade or (255, 255, 255, 220))
        _spaced(d, (X + 22 + off, y + off), text, f, shade or (255, 255, 255, 235), 2)

    _compose(draw).save(path)
