from __future__ import annotations

from pathlib import Path

from infosort import importers
from infosort.db import Db
from infosort.ingest import ingest


def test_ingest_creates_items_texts_and_search(data_root: Path, bili_json: Path) -> None:
    db = Db(data_root / "infosort.db")
    try:
        stats = ingest(db, importers.load(bili_json), bili_json)
        assert stats.created == 2
        assert stats.skipped == 0
        rows = db.list_items()
        assert len(rows) == 2
        assert db.list_items(query="收藏"), "中文 FTS5 搜索应命中标题"
        assert db.list_items(query="不存在的词") == []
        assert stats.batch_id
    finally:
        db.close()


def test_ingest_deduplicates(data_root: Path, bili_json: Path) -> None:
    db = Db(data_root / "infosort.db")
    try:
        ingest(db, importers.load(bili_json), bili_json)
        second = ingest(db, importers.load(bili_json), bili_json)
        assert second.created == 0
        assert second.skipped == 2
        assert len(db.list_items()) == 2
    finally:
        db.close()


def test_ytdlp_ingest_status(data_root: Path, ytdlp_dir: Path) -> None:
    db = Db(data_root / "infosort.db")
    try:
        ingest(db, importers.load(ytdlp_dir), ytdlp_dir)
        by_title = {row["title"]: row for row in db.list_items()}
        assert by_title["示例视频"]["status"] == "ready"
        assert by_title["无字幕视频"]["status"] == "needs_text"
        segments = db.get_segments(by_title["示例视频"]["id"])
        assert len(segments) == 2
    finally:
        db.close()


def test_collection_created(data_root: Path, bili_json: Path) -> None:
    db = Db(data_root / "infosort.db")
    try:
        ingest(db, importers.load(bili_json), bili_json)
        row = db.collection_by_name("信息管理")
        assert row is not None
        items = db.list_items(collection_name="信息管理")
        assert len(items) == 2
    finally:
        db.close()
