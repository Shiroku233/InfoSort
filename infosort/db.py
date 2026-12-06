"""SQLite 存储：条目/文本/分段/摘要/运行/消耗，FTS5 搜索（docs/05 §4）。"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Self

from . import ids
from .timeutil import utc_now_iso

SCHEMA = """
CREATE TABLE IF NOT EXISTS import_batches (
    id TEXT PRIMARY KEY,
    source_tool TEXT,
    path TEXT,
    file_count INTEGER DEFAULT 0,
    item_count INTEGER DEFAULT 0,
    status TEXT DEFAULT 'ok',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS collections (
    id TEXT PRIMARY KEY,
    platform TEXT,
    name TEXT,
    item_count INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS items (
    id TEXT PRIMARY KEY,
    source_ref TEXT UNIQUE,
    platform TEXT NOT NULL,
    platform_item_id TEXT,
    kind TEXT,
    url TEXT,
    url_norm TEXT,
    title TEXT,
    author TEXT,
    duration_sec INTEGER,
    published_at TEXT,
    imported_at TEXT NOT NULL,
    content_type TEXT,
    collection_id TEXT,
    content_hash TEXT,
    status TEXT NOT NULL,
    missing_fields TEXT,
    created_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_items_platform ON items(platform);
CREATE INDEX IF NOT EXISTS idx_items_collection ON items(collection_id);
CREATE INDEX IF NOT EXISTS idx_items_status ON items(status);
CREATE INDEX IF NOT EXISTS idx_items_url_norm ON items(url_norm);
CREATE INDEX IF NOT EXISTS idx_items_platform_item ON items(platform, platform_item_id);

CREATE TABLE IF NOT EXISTS texts (
    item_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    text TEXT NOT NULL,
    lang TEXT,
    char_count INTEGER,
    hash TEXT,
    PRIMARY KEY (item_id, kind)
);

CREATE TABLE IF NOT EXISTS segments (
    item_id TEXT NOT NULL,
    seq INTEGER NOT NULL,
    start_ms INTEGER,
    end_ms INTEGER,
    text TEXT NOT NULL,
    PRIMARY KEY (item_id, seq)
);

CREATE TABLE IF NOT EXISTS media_files (
    item_id TEXT PRIMARY KEY,
    path TEXT NOT NULL,
    kind TEXT
);

CREATE TABLE IF NOT EXISTS notes (
    item_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    content TEXT NOT NULL,
    meta_json TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL,
    PRIMARY KEY (item_id, kind)
);

CREATE TABLE IF NOT EXISTS summaries (
    id TEXT PRIMARY KEY,
    item_id TEXT,
    run_id TEXT,
    style TEXT,
    content_md TEXT,
    model TEXT,
    prompt_version TEXT,
    template_version TEXT,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    selection_json TEXT,
    policy_json TEXT,
    status TEXT,
    started_at TEXT,
    finished_at TEXT,
    error TEXT
);

CREATE TABLE IF NOT EXISTS consumption_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT,
    items INTEGER,
    total_duration_sec INTEGER,
    chunks INTEGER,
    llm_calls INTEGER,
    asr_sec INTEGER DEFAULT 0,
    elapsed_ms INTEGER,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT
);

CREATE VIRTUAL TABLE IF NOT EXISTS items_fts USING fts5(
    item_id UNINDEXED,
    title,
    body,
    tokenize = 'unicode61'
);
"""


class Db:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # FastAPI 的同步依赖与同步端点可能落在不同线程；连接按请求独占，
        # 但 SQLite 默认会拒绝跨线程使用，这里放开线程检查。
        self.conn = sqlite3.connect(str(self.path), timeout=10, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA busy_timeout=10000")
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    # -- 生命周期 ---------------------------------------------------------
    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # -- 导入批次 / 收藏夹 -------------------------------------------------
    def add_import_batch(
        self, source_tool: str, path: str, file_count: int, item_count: int, status: str = "ok"
    ) -> str:
        batch_id = ids.import_batch_id()
        self.conn.execute(
            "INSERT INTO import_batches(id, source_tool, path, file_count, item_count, status, created_at)"
            " VALUES (?,?,?,?,?,?,?)",
            (batch_id, source_tool, path, file_count, item_count, status, utc_now_iso()),
        )
        self.conn.commit()
        return batch_id

    def ensure_collection(self, platform: str, name: str | None) -> str | None:
        if not name:
            return None
        row = self.conn.execute(
            "SELECT id FROM collections WHERE platform=? AND name=?", (platform, name)
        ).fetchone()
        if row:
            return row["id"]
        cid = ids.collection_id()
        self.conn.execute(
            "INSERT INTO collections(id, platform, name, item_count) VALUES (?,?,?,0)",
            (cid, platform, name),
        )
        self.conn.commit()
        return cid

    def collection_by_name(self, name: str) -> sqlite3.Row | None:
        return self.conn.execute(
            "SELECT * FROM collections WHERE name=? ORDER BY rowid LIMIT 1", (name,)
        ).fetchone()

    # -- 条目 -------------------------------------------------------------
    def upsert_item(self, item: dict) -> tuple[str, bool]:
        """按 source_ref → url_norm → (platform, platform_item_id) 去重（docs/05 §11）。"""
        existing = self._find_existing(item)
        if existing:
            self._fill_missing(existing, item)
            return existing, False
        self.conn.execute(
            "INSERT INTO items(id, source_ref, platform, platform_item_id, kind, url, url_norm,"
            " title, author, duration_sec, published_at, imported_at, content_type, collection_id,"
            " content_hash, status, missing_fields, created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                item["id"],
                item["source_ref"],
                item["platform"],
                item.get("platform_item_id"),
                item.get("kind"),
                item.get("url"),
                item.get("url_norm"),
                item.get("title"),
                item.get("author"),
                item.get("duration_sec"),
                item.get("published_at"),
                item["imported_at"],
                item.get("content_type"),
                item.get("collection_id"),
                item.get("content_hash"),
                item["status"],
                json.dumps(item.get("missing_fields", []), ensure_ascii=False),
                utc_now_iso(),
            ),
        )
        self.conn.commit()
        return item["id"], True

    def _find_existing(self, item: dict) -> str | None:
        row = self.conn.execute(
            "SELECT id FROM items WHERE source_ref=?", (item["source_ref"],)
        ).fetchone()
        if row:
            return row["id"]
        if item.get("url_norm"):
            row = self.conn.execute(
                "SELECT id FROM items WHERE url_norm=?", (item["url_norm"],)
            ).fetchone()
            if row:
                return row["id"]
        if item.get("platform_item_id"):
            row = self.conn.execute(
                "SELECT id FROM items WHERE platform=? AND platform_item_id=?",
                (item["platform"], item["platform_item_id"]),
            ).fetchone()
            if row:
                return row["id"]
        return None

    def _fill_missing(self, existing_id: str, item: dict) -> None:
        self.conn.execute(
            "UPDATE items SET"
            " title=COALESCE(NULLIF(title,''), ?),"
            " author=COALESCE(NULLIF(author,''), ?),"
            " duration_sec=COALESCE(duration_sec, ?),"
            " published_at=COALESCE(published_at, ?),"
            " collection_id=COALESCE(collection_id, ?)"
            " WHERE id=?",
            (
                item.get("title"),
                item.get("author"),
                item.get("duration_sec"),
                item.get("published_at"),
                item.get("collection_id"),
                existing_id,
            ),
        )
        self.conn.commit()

    def index_item(self, item_id: str, title: str, body: str) -> None:
        from .tokenize import search_text

        self.conn.execute("DELETE FROM items_fts WHERE item_id=?", (item_id,))
        self.conn.execute(
            "INSERT INTO items_fts(item_id, title, body) VALUES (?,?,?)",
            (item_id, search_text(title), search_text(body)),
        )
        self.conn.commit()

    def set_text(self, item_id: str, kind: str, text: str, lang: str | None = None) -> None:
        import hashlib

        self.conn.execute(
            "INSERT OR REPLACE INTO texts(item_id, kind, text, lang, char_count, hash)"
            " VALUES (?,?,?,?,?,?)",
            (
                item_id,
                kind,
                text,
                lang,
                len(text),
                hashlib.sha256(text.encode("utf-8")).hexdigest(),
            ),
        )
        self.conn.commit()

    def get_text(self, item_id: str) -> sqlite3.Row | None:
        return self.conn.execute(
            "SELECT * FROM texts WHERE item_id=?"
            " ORDER BY CASE kind WHEN 'subtitle' THEN 0 WHEN 'article' THEN 1 ELSE 2 END, rowid"
            " LIMIT 1",
            (item_id,),
        ).fetchone()

    def add_segments(self, item_id: str, segments: list) -> None:
        rows = [
            (item_id, i, seg.start_ms, seg.end_ms, seg.text) for i, seg in enumerate(segments or [])
        ]
        if not rows:
            return
        self.conn.executemany(
            "INSERT OR REPLACE INTO segments(item_id, seq, start_ms, end_ms, text)"
            " VALUES (?,?,?,?,?)",
            rows,
        )
        self.conn.commit()

    def get_segments(self, item_id: str) -> list[sqlite3.Row]:
        return list(
            self.conn.execute(
                "SELECT start_ms, end_ms, text FROM segments WHERE item_id=? ORDER BY seq",
                (item_id,),
            )
        )

    def get_item(self, item_id: str) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()

    def set_duration(self, item_id: str, seconds: int) -> None:
        """补全缺失时长（BiliShelf 导出不含 duration，任务下载后可从媒体探测）。"""
        if not seconds or seconds <= 0:
            return
        self.conn.execute(
            "UPDATE items SET duration_sec=? WHERE id=? AND (duration_sec IS NULL OR duration_sec<=0)",
            (int(seconds), item_id),
        )
        self.conn.commit()

    def delete_item(self, item_id: str) -> bool:
        """删除条目及其字幕/分段/笔记/摘要/媒体关联；不删除用户本地源视频。"""
        row = self.get_item(item_id)
        if row is None:
            return False
        collection_id = row["collection_id"]
        with self.conn:
            for table in ("texts", "segments", "media_files", "notes", "summaries", "items_fts"):
                self.conn.execute(f"DELETE FROM {table} WHERE item_id=?", (item_id,))
            self.conn.execute("DELETE FROM items WHERE id=?", (item_id,))
            if collection_id:
                self.conn.execute(
                    "UPDATE collections SET item_count=MAX(0, item_count-1) WHERE id=?",
                    (collection_id,),
                )
        return True

    def list_items(
        self,
        *,
        platform: str | None = None,
        status: str | None = None,
        collection_id: str | None = None,
        collection_name: str | None = None,
        query: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[sqlite3.Row]:
        sql = "SELECT i.* FROM items i"
        where: list[str] = []
        params: list[object] = []
        if collection_name and not collection_id:
            row = self.collection_by_name(collection_name)
            collection_id = row["id"] if row else "__none__"
        if platform:
            where.append("i.platform=?")
            params.append(platform)
        if status:
            where.append("i.status=?")
            params.append(status)
        if collection_id:
            where.append("i.collection_id=?")
            params.append(collection_id)
        if query:
            from .tokenize import search_text

            terms = search_text(query)
            if not terms:
                return []
            where.append("i.id IN (SELECT item_id FROM items_fts WHERE items_fts MATCH ?)")
            params.append(terms)
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY i.imported_at DESC, i.id LIMIT ? OFFSET ?"
        params.extend([limit, offset])
        return list(self.conn.execute(sql, params))

    # -- 摘要 / 运行 -------------------------------------------------------
    def add_summary(
        self,
        *,
        item_id: str | None,
        run_id: str,
        style: str,
        content_md: str,
        model: str = "none",
        prompt_version: str = "v1",
        template_version: str = "v1",
    ) -> str:
        sid = ids.summary_id()
        self.conn.execute(
            "INSERT INTO summaries(id, item_id, run_id, style, content_md, model,"
            " prompt_version, template_version, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
            (
                sid,
                item_id,
                run_id,
                style,
                content_md,
                model,
                prompt_version,
                template_version,
                utc_now_iso(),
            ),
        )
        self.conn.commit()
        return sid

    def start_run(self, selection: dict, policy: dict) -> str:
        rid = ids.run_id()
        self.conn.execute(
            "INSERT INTO runs(id, selection_json, policy_json, status, started_at)"
            " VALUES (?,?,?,?,?)",
            (
                rid,
                json.dumps(selection, ensure_ascii=False),
                json.dumps(policy, ensure_ascii=False),
                "running",
                utc_now_iso(),
            ),
        )
        self.conn.commit()
        return rid

    def finish_run(self, rid: str, status: str, error: str | None = None) -> None:
        self.conn.execute(
            "UPDATE runs SET status=?, finished_at=?, error=? WHERE id=?",
            (status, utc_now_iso(), error, rid),
        )
        self.conn.commit()

    def add_consumption(
        self,
        *,
        run_id: str,
        items: int,
        total_duration_sec: int,
        chunks: int,
        llm_calls: int,
        elapsed_ms: int,
        asr_sec: int = 0,
    ) -> None:
        self.conn.execute(
            "INSERT INTO consumption_log(run_id, items, total_duration_sec, chunks, llm_calls,"
            " asr_sec, elapsed_ms, created_at) VALUES (?,?,?,?,?,?,?,?)",
            (
                run_id,
                items,
                total_duration_sec,
                chunks,
                llm_calls,
                asr_sec,
                elapsed_ms,
                utc_now_iso(),
            ),
        )
        self.conn.commit()

    def runs_today(self) -> int:
        today = datetime.now(UTC).date().isoformat()
        row = self.conn.execute(
            "SELECT COUNT(*) AS n FROM runs WHERE started_at >= ?", (today,)
        ).fetchone()
        return int(row["n"])

    def set_item_status(self, item_id: str, status: str) -> None:
        self.conn.execute("UPDATE items SET status=? WHERE id=?", (status, item_id))
        self.conn.commit()

    def set_text_kind(self, item_id: str, kind: str) -> None:
        self.conn.execute("UPDATE texts SET kind=? WHERE item_id=?", (kind, item_id))
        self.conn.commit()

    # -- 设置 -------------------------------------------------------------
    def get_setting(self, key: str, default: str | None = None) -> str | None:
        row = self.conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        self.conn.execute("INSERT OR REPLACE INTO settings(key, value) VALUES (?,?)", (key, value))
        self.conn.commit()

    # -- 本地媒体（抖音/小红书下载器产物）--------------------------------
    def set_media_path(self, item_id: str, path: str, kind: str = "video") -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO media_files(item_id, path, kind) VALUES (?,?,?)",
            (item_id, path, kind),
        )
        self.conn.commit()

    def get_media_path(self, item_id: str) -> str | None:
        row = self.conn.execute(
            "SELECT path FROM media_files WHERE item_id=?", (item_id,)
        ).fetchone()
        return row["path"] if row else None

    # -- 笔记缓存（RAW / processed）---------------------------------------
    def save_note(self, item_id: str, kind: str, content: str, meta: dict | None = None) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO notes(item_id, kind, content, meta_json, updated_at)"
            " VALUES (?,?,?,?,?)",
            (item_id, kind, content, json.dumps(meta or {}, ensure_ascii=False), utc_now_iso()),
        )
        self.conn.commit()

    def get_note(self, item_id: str, kind: str) -> sqlite3.Row | None:
        return self.conn.execute(
            "SELECT * FROM notes WHERE item_id=? AND kind=?", (item_id, kind)
        ).fetchone()

    def list_notes(self, item_id: str) -> dict[str, sqlite3.Row]:
        rows = self.conn.execute("SELECT * FROM notes WHERE item_id=?", (item_id,)).fetchall()
        return {row["kind"]: row for row in rows}
