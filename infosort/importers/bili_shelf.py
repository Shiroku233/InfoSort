"""BiliShelf / BilibiliHistoryFetcher 导出（JSON / CSV）导入器。

字段名未知 → 用别名容错（docs/archive/10 §4「字段」）；真实导出样本到位后按实际字段收紧。
"""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Any

from ..text import normalize_url, parse_duration
from .base import ImportedItem, ImportResult, pick

SOURCE_TOOL = "BiliShelf"

_TITLE_KEYS = {"title", "name", "video_title", "subject"}
_LIST_KEYS = ("items", "list", "data", "result", "records", "rows", "favorites", "videos", "medias")


def load(path: str | Path) -> ImportResult:
    p = Path(path)
    if p.suffix.lower() == ".csv":
        return _load_csv(p)
    result = ImportResult(source_tool=SOURCE_TOOL)
    raw = json.loads(p.read_text(encoding="utf-8-sig", errors="replace"))
    if isinstance(raw, dict) and isinstance(raw.get("videos"), list):
        result.files = 1
        result.items.extend(_from_v1(raw))
        return result
    records = _find_records(raw)
    if records is None:
        result.warnings.append(f"{p.name}: 没找到条目数组，跳过")
        return result
    result.files = 1
    for record in records:
        if isinstance(record, dict):
            result.items.append(_from_record(record))
    return result


def _from_v1(root: dict) -> list[ImportedItem]:
    """BiliShelf 新版导出：videos + folders + folderItems（收藏夹关系不在视频上）。"""
    folders = {
        folder.get("id"): folder.get("name")
        for folder in root.get("folders", [])
        if isinstance(folder, dict)
    }
    video_folder: dict[object, object] = {}
    for link in root.get("folderItems", []):
        if isinstance(link, dict) and link.get("videoId") is not None:
            video_folder.setdefault(link.get("videoId"), link.get("folderId"))
    items: list[ImportedItem] = []
    for video in root.get("videos", []):
        if not isinstance(video, dict):
            continue
        folder_name = folders.get(video_folder.get(video.get("id")))
        pages = video.get("pages")
        if isinstance(pages, list) and pages:
            # 多 P 网课：一 P 一条，避免整门课被当成一条处理
            base_url = str(video.get("bvidUrl") or "").split("?")[0]
            for index, page in enumerate(pages, start=1):
                record = dict(video)
                part = (
                    str(page.get("part") or f"P{index}").strip()
                    if isinstance(page, dict)
                    else f"P{index}"
                )
                record["title"] = f"{video.get('title', '')} - P{index} {part}".strip()
                record["bvidUrl"] = f"{base_url}?p={index}"
                record["bvid"] = f"{video.get('bvid', '')}-p{index}"
                record["platform_item_id"] = f"{video.get('bvid', '')}-p{index}"
                if isinstance(page, dict) and page.get("duration"):
                    record["duration"] = page["duration"]
                if folder_name:
                    record["collection"] = folder_name
                items.append(_from_record(record))
            continue
        record = dict(video)
        if folder_name:
            record["collection"] = folder_name
        items.append(_from_record(record))
    return items


def _find_records(obj: Any, depth: int = 0) -> list[dict] | None:
    if depth > 5 or obj is None:
        return None
    if isinstance(obj, list):
        dicts = [x for x in obj if isinstance(x, dict)]
        if dicts and any(
            any(k in {kk.lower() for kk in d} for k in _TITLE_KEYS) for d in dicts[:3]
        ):
            return dicts
        return None
    if isinstance(obj, dict):
        for key in _LIST_KEYS:
            if key in obj:
                found = _find_records(obj[key], depth + 1)
                if found:
                    return found
        for value in obj.values():
            found = _find_records(value, depth + 1)
            if found:
                return found
    return None


def _load_csv(path: Path) -> ImportResult:
    from ..text import read_text_auto

    result = ImportResult(source_tool=SOURCE_TOOL, files=1)
    reader = csv.DictReader(io.StringIO(read_text_auto(path)))
    for row in reader:
        result.items.append(_from_record(dict(row)))
    return result


def _from_record(record: dict) -> ImportedItem:
    title = pick(record, "title", "name", "video_title", "subject", default="")
    url = pick(
        record,
        "url",
        "link",
        "link_url",
        "video_url",
        "short_link",
        "share_url",
        "href",
        "bvidUrl",
        "bvidurl",
        default="",
    )
    bvid = pick(record, "bvid", "platform_item_id", "video_id", "bvid_str", default="")
    avid = pick(record, "avid", "aid", "id", default="")
    native = str(bvid or avid or "")
    if not url and native.startswith("BV"):
        url = f"https://www.bilibili.com/video/{native}"
    duration = parse_duration(
        pick(record, "duration", "duration_sec", "length", "video_duration", "duration_second")
    )
    content = pick(record, "content", "subtitle", "transcript")
    description = pick(record, "description", "desc", "intro", default="")
    item = ImportedItem(
        platform="bilibili",
        title=str(title).strip(),
        url=normalize_url(str(url)) or str(url or ""),
        platform_item_id=native,
        author=str(
            pick(
                record,
                "author",
                "up_name",
                "up主",
                "owner",
                "uploader",
                "uname",
                "nickname",
                default="",
            )
        ).strip(),
        duration_sec=duration,
        published_at=pick(
            record,
            "pubdate",
            "publish_time",
            "published_at",
            "pub_time",
            "ctime",
            "date",
            "publishAt",
            "publishat",
        ),
        collection=pick(
            record,
            "collection",
            "folder",
            "favorite_name",
            "fav_name",
            "collection_name",
            "收藏夹",
            "folders",
        ),
        kind="video",
        source_tool=SOURCE_TOOL,
    )
    if content:
        item.with_content(
            str(content), "subtitle" if pick(record, "content_type") == "subtitle" else "article"
        )
    elif description:
        # 收藏清单通常只有简介：标成 description，状态进 needs_text，等 yt-dlp 补字幕
        item.with_content(str(description), "description")
    return item
