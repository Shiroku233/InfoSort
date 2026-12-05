"""本地视频目录导入：抖音/小红书下载器产出的 mp4 + sidecar JSON（P2b）。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .base import ImportedItem, ImportResult

SOURCE_TOOL = "Local video"
VIDEO_SUFFIXES = {".mp4", ".mkv", ".webm", ".mov", ".flv", ".m4v"}


def _first(data: dict, *keys: str) -> Any:
    for key in keys:
        value = data.get(key)
        if isinstance(value, (str, int, float)) and str(value).strip():
            return value
    return None


def _load_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig", errors="replace"))
    except (OSError, json.JSONDecodeError):
        return {}
    if isinstance(data, list) and data and isinstance(data[0], dict):
        return data[0]
    return data if isinstance(data, dict) else {}


def _sidecar(video: Path) -> dict:
    for name in (f"{video.stem}.json", f"{video.stem}.info.json", f"{video.stem}.meta.json"):
        candidate = video.with_name(name)
        if candidate.exists():
            return _load_json(candidate)
    # 下载器有时把 JSON 放在同目录，且一目录一条
    neighbours = [p for p in video.parent.glob("*.json") if p.name != "info.json"]
    if len(neighbours) == 1:
        return _load_json(neighbours[0])
    return {}


def _duration(data: dict) -> int | None:
    raw = _first(data, "duration", "duration_sec", "video_duration", "length")
    if raw is None and isinstance(data.get("video"), dict):
        raw = _first(data["video"], "duration")
    if raw is None:
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    if value > 1000:
        value /= 1000
    return int(value) if value > 0 else None


def _author(data: dict) -> str:
    value = _first(data, "nickname", "author", "uploader", "user_name")
    if isinstance(data.get("author"), dict):
        value = _first(data["author"], "nickname", "name", "unique_id") or value
    return str(value).strip() if value else ""


def _platform(path: Path, data: dict) -> str:
    text = f"{path} {json.dumps(data, ensure_ascii=False)[:500]}".lower()
    if "aweme" in text or "douyin" in text:
        return "douyin"
    if "xiaohongshu" in text or "xhs" in text or "note_id" in data:
        return "xhs"
    return "local"


def _title(path: Path, data: dict) -> str:
    value = _first(data, "desc", "title", "aweme_desc", "caption", "text", "content")
    if value:
        return str(value).strip()[:200]
    return path.stem.replace("_", " ").strip()[:200] or "未命名视频"


def load(path: str | Path) -> ImportResult:
    p = Path(path)
    result = ImportResult(source_tool=SOURCE_TOOL)
    if p.is_file():
        videos = [p] if p.suffix.lower() in VIDEO_SUFFIXES else []
    else:
        videos = sorted(
            candidate
            for candidate in p.rglob("*")
            if candidate.is_file() and candidate.suffix.lower() in VIDEO_SUFFIXES
        )
    for video in videos:
        result.files += 1
        data = _sidecar(video)
        item = ImportedItem(
            platform=_platform(video, data),
            title=_title(video, data),
            url=str(_first(data, "share_url", "webpage_url", "url", "aweme_url") or ""),
            platform_item_id=str(
                _first(data, "aweme_id", "note_id", "id", "item_id") or video.stem
            ),
            author=_author(data),
            duration_sec=_duration(data),
            published_at=_first(data, "create_time", "publish_time", "time"),
            kind="video",
            source_tool=SOURCE_TOOL,
        )
        item.media_path = str(video.resolve())
        result.items.append(item)
    if p.is_dir() and not videos:
        result.warnings.append(f"{p}: 没找到 mp4/mkv 视频文件")
    return result
