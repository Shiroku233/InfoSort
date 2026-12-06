"""后台任务：补字幕 / 抽画面（Web UI 轮询进度）。"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException

from ... import media, tasks
from ...db import Db
from ..deps import get_db, get_root
from ..schemas import AsrTaskRequest, FramesTaskRequest

router = APIRouter(prefix="/api/tasks", tags=["tasks"])


@router.post("/asr")
def start_asr(
    request: AsrTaskRequest,
    db: Db = Depends(get_db),
    root: Path = Depends(get_root),
) -> dict:
    row = db.get_item(request.item_id)
    if row is None:
        raise HTTPException(status_code=404, detail="条目不存在")
    return tasks.submit(
        "asr",
        request.item_id,
        lambda: media.transcribe_item(root, request.item_id, force=request.force),
        title=row["title"] or "",
    )


@router.post("/frames")
def start_frames(
    request: FramesTaskRequest,
    db: Db = Depends(get_db),
    root: Path = Depends(get_root),
) -> dict:
    row = db.get_item(request.item_id)
    if row is None:
        raise HTTPException(status_code=404, detail="条目不存在")
    return tasks.submit(
        "frames",
        request.item_id,
        lambda: media.extract_frames(root, request.item_id, request.count or None),
        title=row["title"] or "",
    )


@router.get("")
def list_tasks() -> dict:
    return {"items": tasks.recent()}


@router.get("/{task_id}")
def get_task(task_id: str) -> dict:
    task = tasks.get(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    return task
