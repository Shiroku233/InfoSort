"""yt-dlp 文件夹导入器：*.info.json + *.vtt / *.srt（docs/archive/10 §2）。"""

from __future__ import annotations

import json
from pathlib import Path

from ..subtitles import Segment, parse_subtitle_path
from ..text import detect_platform, normalize_url, parse_duration
from .base import ImportedItem, ImportResult, pick

SOURCE_TOOL = "yt-dlp"
_LANG_PRIORITY = ("zh-hans", "zh-cn", "zh", "ai-zh", "zh-hant", "zh-tw", "en", "ai-en")


def load(path: str | Path) -> ImportResult:
    p = Path(path)
    folder = p.parent if p.is_file() else p
    if p.is_file() and not p.name.endswith(".info.json"):
        return ImportResult(source_tool=SOURCE_TOOL, warnings=[f"{p.name}: 不是 .info.json"])
    info_files = [p] if p.is_file() else sorted(folder.rglob("*.info.json"))
    result = ImportResult(source_tool=SOURCE_TOOL)
    for info_file in info_files:
        result.files += 1
        result.items.append(_from_info(info_file))
    return result


def _from_info(info_path: Path) -> ImportedItem:
    data = json.loads(info_path.read_text(encoding="utf-8-sig", errors="replace"))
    title = str(pick(data, "title", "fulltitle", default=info_path.stem)).strip()
    url = str(pick(data, "webpage_url", "original_url", "url", default="")).strip()
    extractor = str(pick(data, "extractor_key", "extractor", "ie_key", default=""))
    platform = "bilibili" if "bili" in extractor.lower() else detect_platform(url)
    if platform == "web" and "bilibili" in url:
        platform = "bilibili"
    duration = parse_duration(pick(data, "duration", "duration_string"))
    native = str(pick(data, "id", "display_id", default=""))
    part = _part_number(url)
    if part and part > 1 and not native.endswith((f"-p{part}", f"_p{part}")):
        native = f"{native}-p{part}"
    item = ImportedItem(
        platform=platform,
        title=title,
        url=normalize_url(url) or url,
        platform_item_id=native,
        author=str(pick(data, "uploader", "channel", "creator", "uploader_id", default="")).strip(),
        duration_sec=duration,
        published_at=pick(data, "timestamp", "release_timestamp", "upload_date"),
        description=str(pick(data, "description", default="") or ""),
        kind="video",
        source_tool=SOURCE_TOOL,
    )
    segments, lang = _best_subtitle(info_path)
    if segments:
        item.with_segments(segments, lang)
    return item


def _part_number(url: str) -> int | None:
    """多 P 课程：同一 BV 的不同 p 必须是不同条目（否则会互相去重）。"""
    from urllib.parse import parse_qs, urlsplit

    query = parse_qs(urlsplit(url or "").query)
    raw = (query.get("p") or [""])[0]
    return int(raw) if raw.isdigit() else None


def _best_subtitle(info_path: Path) -> tuple[list[Segment], str | None]:
    base = info_path.name[: -len(".info.json")]
    candidates: list[tuple[int, Path, str]] = []
    for sibling in info_path.parent.iterdir():
        if not sibling.is_file() or not sibling.name.startswith(base):
            continue
        suffix = sibling.name[len(base) :]
        if not suffix.startswith("."):
            continue
        lang = suffix.strip(".").rsplit(".", 1)[0]
        if sibling.suffix.lower() not in {".vtt", ".srt"}:
            continue
        key = lang.lower()
        rank = _LANG_PRIORITY.index(key) if key in _LANG_PRIORITY else len(_LANG_PRIORITY)
        candidates.append((rank, sibling, lang))
    if not candidates:
        return [], None
    candidates.sort(key=lambda c: (c[0], c[1].name))
    _, path, lang = candidates[0]
    return parse_subtitle_path(path), lang or None
