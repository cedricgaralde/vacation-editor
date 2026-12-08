#!/usr/bin/env python3
"""Translate the skill's generated (Chinese-UI) dashboard/storyboard HTML to English.
Only touches generated output files. usage: translate_review.py DIR"""
import re, sys
from pathlib import Path

# longest first, so compound phrases win over their parts
PAIRS = [
    ("暂无QC帧。请指定 --video 参数提供成品视频路径。", "No QC frames yet — the final video hasn't been rendered (it will be added after rendering)."),
    ("每30秒截取一帧 · 点击放大", "one frame every 30 s · click to enlarge"),
    ("含段落标题overlay+BGM", "with section title overlays + BGM"),
    ("每根柱子代表一条素材", "each bar is one clip"),
    ("未在成品中使用", "not used in the edit"),
    ("PANEL 1: 素材总览", "PANEL 1: Clip overview"),
    ("PANEL 2: 成品质量检查", "PANEL 2: Final video QC"),
    ("✅ 成品质量检查", "✅ Final video QC"),
    ("📋 素材总览", "📋 Clip overview"),
    ("剪辑仪表盘", "Edit dashboard"),
    ("分镜方案", "Storyboard"),
    ("BGM建议", "BGM suggestion"),
    ("定时抽帧预览", "Timed frame preview"),
    ("每30秒一帧", "one frame / 30 s"),
    ("点击查看详情", "click for details"),
    ("使用情况：", "Usage: "), ("使用比例：", "Used share: "), ("使用时长", "Used time"),
    ("语音内容：", "Speech: "), ("画面：", "Visual: "), ("时长：", "Duration: "),
    ("时长分布", "Duration distribution"),
    ("素材总时长", "Total footage"), ("总素材数", "Total clips"), ("素材库", "Clip library"),
    ("成品时长", "Final length"), ("文件大小", "File size"), ("检查帧数", "QC frames"),
    ("段落数", "Sections"),
    ("🎙 含语音", "🎙 Has speech"), ("含语音", "Has speech"),
    ("✅ 已使用", "✅ Used"), ("❌ 未使用", "❌ Unused"),
    ("已使用", "Used"), ("未使用", "Unused"), ("已用", "used"), ("弃用", "unused"),
    ("全部", "All"),
    ("个片段", " cuts"), ("个段落", " sections"),
    ("编码", " codec"),
    ("段落", "Section "), ("片段", "Cuts"),
    ("分钟", " min"), ("帧", " frames"), ("秒", "s"), ("条", ""),
]


def translate(text):
    for zh, en in PAIRS:
        text = text.replace(zh, en)
    return text


for p in [Path(sys.argv[1]) / "dashboard.html", Path(sys.argv[1]) / "storyboard" / "index.html"]:
    t = translate(p.read_text(encoding="utf-8"))
    t = t.replace('lang="zh-CN"', 'lang="en"').replace('lang="zh"', 'lang="en"')
    p.write_text(t, encoding="utf-8")
    left = sorted(set(re.findall(r"[一-鿿]+", t)))
    print(p, "untranslated:", left[:20])
