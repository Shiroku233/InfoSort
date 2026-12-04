"""归一化：把导入记录变成 docs/05 §4 的 item（ID/URL/状态/缺失字段）。"""

from __future__ import annotations

import hashlib

from .importers.base import ImportedItem
from .text import detect_platform, native_id_from_url, normalize_url, sanitize_filename
from .timeutil import parse_datetime, utc_now_iso

VIDEO_PLATFORMS = {"bilibili", "douyin"}


def build_item(imported: ImportedItem, imported_at: str | None = None) -> dict:
    url = normalize_url(imported.url) or (imported.url or "").strip()
    platform = detect_platform(url, imported.platform)
    native = (imported.platform_item_id or "").strip() or native_id_from_url(url)
    kind = imported.kind or ("video" if platform in VIDEO_PLATFORMS else "web")
    if not native:
        native = "h" + hashlib.sha1(f"{url}|{imported.title}".encode()).hexdigest()[:12]

    title = _clean_title(imported.title) or _title_from_url(url) or "无标题"
    missing: list[str] = []
    if not imported.title.strip():
        missing.append("title")
    if not url:
        missing.append("url")
    if not imported.author:
        missing.append("author")

    if "title" in missing or "url" in missing:
        status = "needs_review"
    elif imported.content_type in {"subtitle", "article"} and imported.content.strip():
        status = "ready"
    else:
        # 只有简介/什么都没有：缺字幕或正文
        status = "needs_text"

    content_hash = hashlib.sha256(imported.content.encode("utf-8")).hexdigest() if imported.content else ""

    return {
        "id": _ulid(),
        "source_ref": f"{platform}:{kind}:{native}",
        "platform": platform,
        "platform_item_id": native,
        "kind": kind,
        "url": url,
        "url_norm": url,
        "title": title,
        "author": imported.author.strip(),
        "duration_sec": imported.duration_sec,
        "published_at": parse_datetime(imported.published_at),
        "imported_at": imported_at or utc_now_iso(),
        "content_type": imported.content_type,
        "content_hash": content_hash,
        "status": status,
        "missing_fields": missing,
    }


def _ulid() -> str:
    from .ids import new_ulid

    return new_ulid()


def _clean_title(title: str) -> str:
    text = (title or "").replace("\u200b", "").replace("\ufeff", "")
    return " ".join(text.split()).strip()


def _title_from_url(url: str) -> str:
    """URL 里没有标题时，用文件名/路径末段兜底；仍为空则返回空串。"""
    if not url:
        return ""
    tail = url.rstrip("/").rsplit("/", 1)[-1]
    if "." in tail:
        tail = tail.rsplit(".", 1)[0]
    return sanitize_filename(tail, max_len=60) if tail and not tail.startswith("BV") else ""
