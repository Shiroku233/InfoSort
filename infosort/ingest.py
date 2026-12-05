"""入库：导入结果 → items/texts/segments + FTS 索引（docs/05 §4/§11）。"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .db import Db
from .importers.base import ImportedItem, ImportResult
from .normalize import build_item


@dataclass
class IngestStats:
    batch_id: str = ""
    total: int = 0
    created: int = 0
    skipped: int = 0
    upgraded: int = 0
    downgraded: int = 0
    needs_text: int = 0
    needs_review: int = 0
    collections: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def as_row(self) -> dict:
        return {
            "total": self.total,
            "created": self.created,
            "skipped": self.skipped,
            "upgraded": self.upgraded,
            "downgraded": self.downgraded,
            "needs_text": self.needs_text,
            "needs_review": self.needs_review,
        }


def ingest(db: Db, result: ImportResult, path: str | Path) -> IngestStats:
    stats = IngestStats(warnings=list(result.warnings))
    for imported in result.items:
        stats.total += 1
        item = build_item(imported)
        collection_id = db.ensure_collection(item["platform"], imported.collection)
        item["collection_id"] = collection_id
        if collection_id and imported.collection not in stats.collections:
            stats.collections.append(imported.collection or "")
        item_id, created = db.upsert_item(item)
        if imported.media_path:
            db.set_media_path(item_id, imported.media_path)
        if not created:
            stats.skipped += 1
            if _upgrade_content(db, item_id, imported, item["title"]):
                stats.upgraded += 1
            elif _mark_description_only(db, item_id, imported):
                stats.downgraded += 1
            continue
        stats.created += 1
        _store_content(db, item_id, imported, item["title"])
        if item["status"] == "needs_text":
            stats.needs_text += 1
        elif item["status"] == "needs_review":
            stats.needs_review += 1
    stats.batch_id = db.add_import_batch(
        result.source_tool or "unknown", str(path), result.files, stats.created
    )
    return stats


def _upgrade_content(db: Db, item_id: str, imported: ImportedItem, title: str) -> bool:
    """重复导入时补全文本：收藏清单只有简介，yt-dlp 抓到字幕后要把同一条升级。"""
    if imported.content_type not in {"subtitle", "article"} or not imported.content.strip():
        return False
    current = db.get_text(item_id)
    if current and current["kind"] == "subtitle" and current["char_count"] >= len(imported.content):
        return False
    db.set_text(item_id, imported.content_type, imported.content, imported.lang)
    if imported.segments:
        db.add_segments(item_id, imported.segments)
    db.conn.execute(
        "UPDATE items SET status='ready', content_type=?, duration_sec=COALESCE(duration_sec, ?)"
        " WHERE id=?",
        (imported.content_type, imported.duration_sec, item_id),
    )
    db.conn.commit()
    db.index_item(item_id, title, imported.content)
    return True


def _mark_description_only(db: Db, item_id: str, imported: ImportedItem) -> bool:
    """本次导入只有简介（description）时，把库里同一条从 ready 纠正为 needs_text。

    旧版本把 BiliShelf 的简介存成了 article；重新导入 BiliShelf 时靠
    content_type=description 这个信号纠正，不靠字数猜。
    """
    if imported.content_type != "description":
        return False
    text = db.get_text(item_id)
    item = db.get_item(item_id)
    if text is None or item is None or item["status"] != "ready":
        return False
    if text["kind"] == "subtitle":
        return False
    if text["kind"] == "article":
        db.set_text_kind(item_id, "description")
    db.set_item_status(item_id, "needs_text")
    return True


def _store_content(db: Db, item_id: str, imported: ImportedItem, title: str) -> None:
    kinds = {"subtitle", "article", "description"}
    kind = imported.content_type if imported.content_type in kinds else "article"
    if imported.content:
        db.set_text(item_id, kind, imported.content, imported.lang)
    elif imported.description:
        db.set_text(item_id, "description", imported.description, None)
    if imported.segments:
        db.add_segments(item_id, imported.segments)
    body = imported.content or imported.description
    db.index_item(item_id, title, body)
