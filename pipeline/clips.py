"""How a Clip is named. A Clip is a video file anywhere under the footage folder; its name is its path relative to
that folder ("2026-03-28/2026-03-28_100000_DJI_0101.mov", or just "DJI_0042.MP4" at the top level). Its analysis
lives in analysis/raw/<raw_name>/, where subfolders are joined with "__" so equal file names in two folders
can't collide (top-level clips keep their plain stem, so older runs stay valid)."""
import re
from pathlib import Path

VIDEO = (".mp4", ".mov")
_WHEN = re.compile(r"(20\d{2})-?(\d{2})-?(\d{2})[_ T-]?(\d{6})")


def find(footage):
    """every video under the footage folder, skipping hidden files and folders"""
    footage = Path(footage)
    return sorted(p for p in footage.rglob("*")
                  if p.is_file() and p.suffix.lower() in VIDEO
                  and not any(part.startswith(".") for part in p.relative_to(footage).parts))


def name(path, footage):
    return Path(path).relative_to(footage).as_posix()


def raw_name(clip):
    p = Path(clip)
    return "__".join(p.parent.parts + (p.stem,))


def when(clip):
    """(YYYYMMDD, hhmmss) from a camera-style name like DJI_20261002015100 or 2026-03-28_100000, else None"""
    m = _WHEN.search(Path(clip).name)
    return (m.group(1) + m.group(2) + m.group(3), m.group(4)) if m else None
