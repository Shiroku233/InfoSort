"""Markdown 导入器（MarkDownload / Obsidian Source Sync 等，docs/05 §10.2）。"""

from __future__ import annotations

from pathlib import Path

import frontmatter

from ..text import detect_platform, normalize_url, read_text_auto
from .base import ImportedItem, ImportResult, pick

SOURCE_TOOL = "Markdown"


def load(path: str | Path) -> ImportResult:
    p = Path(path)
    files = [p] if p.is_file() else sorted(p.rglob("*.md"))
    result = ImportResult(source_tool=SOURCE_TOOL)
    for md in files:
        result.files += 1
        result.items.append(_from_path(md))
    return result


def _from_path(p: Path) -> ImportedItem:
    post = frontmatter.loads(read_text_auto(p))
    meta = dict(post.metadata or {})
    body = (post.content or "").strip()
    url = str(
        pick(meta, "source_url", "url", "link", "original_url", "source", default="") or ""
    ).strip()
    platform = detect_platform(url, str(pick(meta, "platform", default="") or ""))
    title = str(pick(meta, "title", default="") or "").strip()
    if not title:
        title = _heading_title(body) or p.stem
    item = ImportedItem(
        platform=platform,
        title=title,
        url=normalize_url(url) or url,
        platform_item_id=str(pick(meta, "id", "slug", "item_id", default="") or ""),
        author=str(pick(meta, "author", "creator", "byline", default="") or "").strip(),
        published_at=pick(meta, "published_at", "published", "date", "created"),
        kind="article" if platform in {"zhihu", "xhs"} else "web",
        source_tool=SOURCE_TOOL,
    )
    if body:
        item.with_content(body, "article")
    return item


def _heading_title(body: str) -> str:
    for line in body.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return ""
