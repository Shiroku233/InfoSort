"""库：条目列表 / 详情 / 收藏夹 / 统计。"""

from __future__ import annotations

import shutil
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query

from ...db import Db
from ...ids import short_id
from ...text import human_duration
from ..deps import get_db, get_root, output_root

router = APIRouter(prefix="/api", tags=["library"])


@router.get("/items")
def list_items(
    query: str | None = None,
    platform: str | None = None,
    status: str | None = None,
    collection: str | None = None,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Db = Depends(get_db),
    root: Path = Depends(get_root),
) -> dict:
    rows = db.list_items(
        query=query,
        platform=platform,
        status=status,
        collection_name=collection,
        limit=limit,
        offset=offset,
    )
    out_root = output_root(db, root)
    items = []
    for row in rows:
        text = db.get_text(row["id"])
        data = dict(row)
        data["chars"] = text["char_count"] if text else 0
        data["duration_text"] = human_duration(row["duration_sec"])
        data["frames"] = _frames_count(out_root, row["id"])
        data["notes"] = [
            note["kind"]
            for note in db.conn.execute(
                "SELECT kind FROM notes WHERE item_id=?", (row["id"],)
            ).fetchall()
        ]
        items.append(data)
    return {"items": items, "count": len(items)}


@router.get("/items/{item_id}")
def get_item(item_id: str, db: Db = Depends(get_db)) -> dict:
    row = db.get_item(item_id)
    if row is None:
        raise HTTPException(status_code=404, detail="条目不存在")
    text = db.get_text(item_id)
    data = dict(row)
    data["text"] = {
        "kind": text["kind"] if text else None,
        "char_count": text["char_count"] if text else 0,
        "preview": (text["text"][:500] if text else ""),
    }
    data["segments"] = len(db.get_segments(item_id))
    return data


@router.delete("/items/{item_id}")
def delete_item(
    item_id: str,
    db: Db = Depends(get_db),
    root: Path = Depends(get_root),
) -> dict:
    if db.get_item(item_id) is None:
        raise HTTPException(status_code=404, detail="条目不存在")
    assets = Path(output_root(db, root)) / "assets"
    asset_dir = assets / short_id(item_id)
    deleted = db.delete_item(item_id)
    if deleted and asset_dir.is_dir():
        shutil.rmtree(asset_dir, ignore_errors=True)
    return {"deleted": deleted, "item_id": item_id}


@router.get("/collections")
def collections(db: Db = Depends(get_db)) -> dict:
    rows = db.conn.execute(
        "SELECT id, platform, name, item_count FROM collections ORDER BY name"
    ).fetchall()
    return {"items": [dict(row) for row in rows]}


@router.get("/stats")
def stats(db: Db = Depends(get_db)) -> dict:
    total = db.conn.execute("SELECT COUNT(*) AS n FROM items").fetchone()["n"]
    by_status = db.conn.execute(
        "SELECT status, COUNT(*) AS n FROM items GROUP BY status"
    ).fetchall()
    by_platform = db.conn.execute(
        "SELECT platform, COUNT(*) AS n FROM items GROUP BY platform"
    ).fetchall()
    return {
        "total": total,
        "by_status": {row["status"]: row["n"] for row in by_status},
        "by_platform": {row["platform"]: row["n"] for row in by_platform},
    }


def _frames_count(out_root: Path, item_id: str) -> int:
    asset_dir = Path(out_root) / "assets" / item_id[-8:].lower()
    return len(list(asset_dir.glob("shot-*.*"))) if asset_dir.is_dir() else 0
