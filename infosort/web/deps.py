"""FastAPI 依赖：数据目录、数据库连接、输出目录。"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

from fastapi import Depends, HTTPException, Request

from ..config import db_path, output_dir
from ..db import Db


def get_root(request: Request) -> Path:
    """数据目录由 create_app 放在 app.state 上，测试可指向临时目录。"""
    return request.app.state.root


def get_db(root: Path = Depends(get_root)) -> Iterator[Db]:
    try:
        db = Db(db_path(root))
    except OSError as exc:
        raise HTTPException(
            status_code=503,
            detail=(
                f"数据目录不可写：{root}（{exc}）。"
                "请把环境变量 INFOSORT_DATA_ROOT 指到一个可写目录后重启。"
            ),
        ) from exc
    try:
        yield db
    finally:
        db.close()


def output_root(db: Db, root: Path) -> Path:
    """设置里覆盖过输出目录就用它，否则用 <数据目录>/output。"""
    stored = db.get_setting("output_dir")
    return Path(stored) if stored else output_dir(root)


def items_by_ids(db: Db, item_ids: list[str]) -> list[sqlite3.Row]:
    items: list[sqlite3.Row] = []
    missing: list[str] = []
    for item_id in item_ids:
        row = db.get_item(item_id)
        if row is None:
            missing.append(item_id)
        else:
            items.append(row)
    if missing:
        raise HTTPException(status_code=404, detail=f"找不到条目：{', '.join(missing)}")
    return items
