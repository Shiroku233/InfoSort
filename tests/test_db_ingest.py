from __future__ import annotations

import threading
from pathlib import Path

from infosort import importers
from infosort.db import Db
from infosort.ingest import ingest


def test_connection_usable_across_threads(work_dir: Path) -> None:
    """FastAPI 的同步依赖与端点可能在不同线程执行，连接必须允许跨线程。"""
    db = Db(work_dir / "cross-thread.db")
    result: dict[str, int] = {}

    def use() -> None:
        result["n"] = db.conn.execute("SELECT 1 AS n").fetchone()["n"]

    thread = threading.Thread(target=use)
    thread.start()
    thread.join()
    db.close()
    assert result["n"] == 1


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


def test_reimport_upgrades_description_to_subtitle(
    data_root: Path, bili_json: Path, ytdlp_dir: Path
) -> None:
    db = Db(data_root / "infosort.db")
    try:
        ingest(db, importers.load(bili_json), bili_json)
        item = next(row for row in db.list_items() if "收藏系统" in row["title"])
        assert item["status"] == "needs_text"
        text = db.get_text(item["id"])
        assert text is not None and text["kind"] == "description"

        stats = ingest(db, importers.load(ytdlp_dir), ytdlp_dir)
        assert stats.upgraded >= 1
        upgraded = db.get_item(item["id"])
        assert upgraded["status"] == "ready"
        assert db.get_text(item["id"])["kind"] == "subtitle"
        assert len(db.get_segments(item["id"])) == 2
        # BiliShelf 2 条 + yt-dlp 新增 1 条（BV1zz），收藏系统那条被补全而不是新建
        assert len(db.list_items()) == 3
    finally:
        db.close()


def test_reimport_marks_stale_description_as_needs_text(
    data_root: Path, bili_json: Path
) -> None:
    db = Db(data_root / "infosort.db")
    try:
        ingest(db, importers.load(bili_json), bili_json)
        item = next(row for row in db.list_items() if "收藏系统" in row["title"])
        db.set_item_status(item["id"], "ready")  # 模拟旧版本留下的错误状态
        stats = ingest(db, importers.load(bili_json), bili_json)
        assert stats.downgraded >= 1
        assert db.get_item(item["id"])["status"] == "needs_text"
    finally:
        db.close()


def test_reimport_marks_legacy_short_article_as_needs_text(
    data_root: Path, bili_json: Path
) -> None:
    db = Db(data_root / "infosort.db")
    try:
        ingest(db, importers.load(bili_json), bili_json)
        item = next(row for row in db.list_items() if "收藏系统" in row["title"])
        # 模拟旧版本：简介被存成 article，状态 ready
        db.set_text_kind(item["id"], "article")
        db.set_item_status(item["id"], "ready")
        stats = ingest(db, importers.load(bili_json), bili_json)
        assert stats.downgraded >= 1
        assert db.get_item(item["id"])["status"] == "needs_text"
        assert db.get_text(item["id"])["kind"] == "description"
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
