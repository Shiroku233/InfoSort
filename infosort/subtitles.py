"""字幕解析：VTT / SRT → 带时间戳的 Segment（不下载、不转码）。"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

_TAG = re.compile(r"<[^>]+>")
_CUE_TIME = re.compile(r"(\d{1,2}):(\d{2}):(\d{2})[.,](\d{1,3})")


@dataclass
class Segment:
    start_ms: int
    end_ms: int
    text: str


def _to_ms(match: re.Match[str]) -> int:
    h, m, s, ms = match.groups()
    return int(h) * 3_600_000 + int(m) * 60_000 + int(s) * 1000 + int(ms.ljust(3, "0"))


def _clean(text: str) -> str:
    text = _TAG.sub("", text)
    text = (
        text.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    )
    return re.sub(r"\s+", " ", text).strip()


def parse_vtt(text: str) -> list[Segment]:
    segments: list[Segment] = []
    blocks = re.split(r"\n\s*\n", text.replace("\r\n", "\n").replace("\r", "\n"))
    previous = ""
    for block in blocks:
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if not lines or lines[0].upper().startswith(("WEBVTT", "NOTE", "STYLE", "REGION")):
            continue
        timing = next((ln for ln in lines if "-->" in ln), None)
        if not timing:
            continue
        times = _CUE_TIME.findall(timing)
        if len(times) < 2:
            continue
        start_match = _CUE_TIME.search(timing)
        end_match = _CUE_TIME.search(timing, timing.index("-->"))
        if start_match is None or end_match is None:
            continue
        start = _to_ms(start_match)
        end = _to_ms(end_match)
        idx = lines.index(timing)
        body = _clean(" ".join(lines[idx + 1 :]))
        if not body or body == previous:
            continue
        previous = body
        segments.append(Segment(start, max(end, start), body))
    return segments


def parse_srt(text: str) -> list[Segment]:
    segments: list[Segment] = []
    blocks = re.split(r"\n\s*\n", text.replace("\r\n", "\n").replace("\r", "\n"))
    previous = ""
    for block in blocks:
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if not lines:
            continue
        timing = next((ln for ln in lines if "-->" in ln), None)
        if not timing:
            continue
        start_match = _CUE_TIME.search(timing)
        end_match = _CUE_TIME.search(timing, timing.index("-->"))
        start = _to_ms(start_match) if start_match else 0
        end = _to_ms(end_match) if end_match else start
        idx = lines.index(timing)
        body = _clean(" ".join(lines[idx + 1 :]))
        if not body or body == previous:
            continue
        previous = body
        segments.append(Segment(start, max(end, start), body))
    return segments


def parse_subtitle_path(path: str | Path) -> list[Segment]:
    p = Path(path)
    raw = p.read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = raw.decode("utf-8", errors="replace")
    return parse_vtt(text) if p.suffix.lower() == ".vtt" else parse_srt(text)


def segments_text(segments: list[Segment]) -> str:
    """字幕转纯文本（按行），用于建索引和摘要。"""
    return "\n".join(seg.text for seg in segments if seg.text)
