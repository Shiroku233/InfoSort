"""通用 JSON 导入契约（docs/05 §10.1 / docs/03 §5.1）。"""

from __future__ import annotations

import json
from pathlib import Path

from ..text import detect_platform, normalize_url, parse_duration
from .base import ImportedItem, ImportResult, pick

SOURCE_TOOL = "generic-json"


def is_contract(data: object) -> bool:
    return isinstance(data, dict) and isinstance(data.get("items"), list)


def load(path: str | Path) -> ImportResult:
    p = Path(path)
    data = json.loads(p.read_text(encoding="utf-8-sig", errors="replace"))
    result = ImportResult(source_tool=str(pick(data, "source_tool", default=SOURCE_TOOL)), files=1)
    platform = str(pick(data, "platform", default="") or "")
    for record in data.get("items", []):
        if not isinstance(record, dict):
            continue
        url = str(pick(record, "url", "source_url", "link", default="") or "").strip()
        item = ImportedItem(
            platform=detect_platform(url, str(pick(record, "platform", default=platform) or "")),
            title=str(pick(record, "title", "name", default="") or "").strip(),
            url=normalize_url(url) or url,
            platform_item_id=str(pick(record, "platform_item_id", "id", default="") or ""),
            author=str(pick(record, "author", "creator", default="") or "").strip(),
            duration_sec=parse_duration(pick(record, "duration_sec", "duration")),
            published_at=pick(record, "published_at", "published", "date"),
            collection=pick(record, "collection", "folder"),
            kind=str(pick(record, "kind", default="") or ""),
            source_tool=SOURCE_TOOL,
        )
        content = pick(record, "content", "body", "text", default="")
        content_type = str(pick(record, "content_type", default="article") or "article")
        if content:
            item.with_content(
                str(content),
                content_type
                if content_type in {"subtitle", "article", "description"}
                else "article",
            )
        result.items.append(item)
    return result
