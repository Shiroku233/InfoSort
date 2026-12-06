"""输出目录里的静态资源（笔记中引用的关键画面）。"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

from ...db import Db
from ..deps import get_db, get_root, output_root

router = APIRouter(prefix="/api/files", tags=["files"])


@router.get("/assets/{sid}/{name}")
def asset_file(
    sid: str,
    name: str,
    db: Db = Depends(get_db),
    root: Path = Depends(get_root),
) -> FileResponse:
    base = (output_root(db, root) / "assets" / sid).resolve()
    path = (base / name).resolve()
    if not path.is_relative_to(base) or not path.is_file():
        raise HTTPException(status_code=404, detail="文件不存在")
    return FileResponse(path)
