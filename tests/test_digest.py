from __future__ import annotations

from pathlib import Path

from infosort import importers
from infosort.db import Db
from infosort.digest import DigestEntry, auto_theme, build_digest
from infosort.ingest import ingest
from infosort.summarize import summarize


def _entries(db: Db, rows: list) -> list[DigestEntry]:
    entries = []
    for row in rows:
        text_row = db.get_text(row["id"])
        entries.append(
            DigestEntry(row, summarize(row["title"], text_row["text"] if text_row else ""))
        )
    return entries


def test_digest_contains_required_sections(
    data_root: Path, bili_json: Path, ytdlp_dir: Path
) -> None:
    db = Db(data_root / "infosort.db")
    try:
        ingest(db, importers.load(bili_json), bili_json)
        ingest(db, importers.load(ytdlp_dir), ytdlp_dir)
        rows = db.list_items(limit=10)
        md = build_digest(_entries(db, rows), theme="信息管理")
        assert "信息管理" in md
        assert "小批量摘要" in md
        assert "## 这批的 5 个要点" in md
        assert "## 清单" in md
        assert "| 标题 | 平台 | 时长 | 一句话 |" in md
        assert "summary_style: digest" in md
    finally:
        db.close()


def test_auto_theme_rules() -> None:
    assert auto_theme(collection="信息管理") == "信息管理"
    assert auto_theme(query="收藏", platform="bilibili") == "bilibili · 收藏"
    assert auto_theme().startswith("小批量摘要 · ")
