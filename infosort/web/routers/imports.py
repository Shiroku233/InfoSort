"""导入：本机路径 / 浏览器上传（文件、文件夹、zip）/ 预览。"""

from __future__ import annotations

import json
import os
import shutil
import uuid
import zipfile
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from ... import importers, media, tasks
from ...db import Db
from ...ingest import ingest
from ..deps import get_db, get_root
from ..schemas import ImportPreviewRequest, ImportRequest

router = APIRouter(prefix="/api/import", tags=["import"])

MAX_UPLOAD_BYTES = 300 * 1024 * 1024
MAX_UPLOAD_FILES = 500


@router.post("/preview")
def import_preview(request: ImportPreviewRequest) -> dict:
    path = Path(request.path)
    if not path.exists():
        raise HTTPException(status_code=400, detail=f"路径不存在：{request.path}")
    try:
        result = importers.load(path)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"解析失败：{exc}") from exc
    items = [
        {
            "index": index,
            "platform": item.platform,
            "title": item.title,
            "url": item.url,
            "author": item.author,
            "duration_sec": item.duration_sec,
            "collection": item.collection,
            "content_type": item.content_type,
            "chars": len(item.content),
            "segments": len(item.segments),
        }
        for index, item in enumerate(result.items[:1000])
    ]
    return {
        "path": str(path),
        "source_tool": result.source_tool,
        "files": result.files,
        "total": len(result.items),
        "items": items,
        "warnings": result.warnings,
    }


@router.post("")
def run_import(
    request: ImportRequest,
    db: Db = Depends(get_db),
    root: Path = Depends(get_root),
) -> dict:
    path = Path(request.path)
    if not path.exists():
        raise HTTPException(status_code=400, detail=f"路径不存在：{request.path}")
    try:
        result = importers.load(path)
        if request.selected is not None:
            wanted = set(request.selected)
            result.items = [item for index, item in enumerate(result.items) if index in wanted]
            if not result.items:
                raise HTTPException(status_code=400, detail="没有选中任何条目")
        stats = ingest(db, result, path)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"导入失败：{exc}") from exc
    return {
        "batch_id": stats.batch_id,
        **stats.as_row(),
        "warnings": stats.warnings,
        "asr_tasks": _queue_asr(db, root),
    }


@router.post("/upload")
async def upload_import(
    files: list[UploadFile] = File(...),
    paths: str = Form(default="[]"),
    db: Db = Depends(get_db),
    root: Path = Depends(get_root),
) -> dict:
    try:
        relative = json.loads(paths)
        if not isinstance(relative, list):
            relative = []
    except json.JSONDecodeError:
        relative = []
    if not files:
        raise HTTPException(status_code=400, detail="没有收到文件")
    if len(files) > MAX_UPLOAD_FILES:
        raise HTTPException(status_code=413, detail=f"一次最多 {MAX_UPLOAD_FILES} 个文件")
    temp = root / "tmp" / "uploads" / uuid.uuid4().hex
    temp.mkdir(parents=True, exist_ok=True)
    total = 0
    try:
        for index, upload in enumerate(files):
            raw_name = (
                str(relative[index]) if index < len(relative) else (upload.filename or "file")
            )
            parts = [part for part in Path(raw_name).parts if part not in {"..", ".", "/", "\\"}]
            if not parts:
                continue
            target = temp.joinpath(*parts)
            data = await upload.read()
            total += len(data)
            if total > MAX_UPLOAD_BYTES:
                raise HTTPException(status_code=413, detail="上传内容超过 300MB")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        _extract_zips(temp)
        result = importers.load(temp)
        stats = ingest(db, result, temp)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"导入失败：{exc}") from exc
    finally:
        shutil.rmtree(temp, ignore_errors=True)
    return {
        "batch_id": stats.batch_id,
        **stats.as_row(),
        "warnings": stats.warnings,
        "asr_tasks": _queue_asr(db, root),
    }


def _queue_asr(db: Db, root: Path) -> list[dict]:
    """导入后默认给缺文字条目排队转写（可用 INFOSORT_AUTO_ASR=0 关闭）。"""
    if os.environ.get("INFOSORT_AUTO_ASR", "1") == "0":
        return []
    missing = db.list_items(status="needs_text", limit=50)
    running = {
        task["item_id"]
        for task in tasks.recent(100)
        if task["kind"] == "asr" and task["status"] == "running"
    }

    def _submit(item_id: str, title: str) -> dict:
        return tasks.submit(
            "asr",
            item_id,
            lambda: media.transcribe_item(root, item_id),
            title=title,
        )

    return [_submit(row["id"], row["title"] or "") for row in missing if row["id"] not in running]


def _extract_zips(folder: Path) -> None:
    """把上传的 zip 解到子目录；拒绝路径穿越。"""
    for archive in list(folder.rglob("*.zip")):
        destination = folder / "unzipped" / archive.stem
        destination.mkdir(parents=True, exist_ok=True)
        try:
            with zipfile.ZipFile(archive) as bundle:
                for member in bundle.infolist():
                    target = (destination / member.filename).resolve()
                    if not target.is_relative_to(destination.resolve()):
                        continue
                    bundle.extract(member, destination)
        except zipfile.BadZipFile:
            continue
        finally:
            archive.unlink(missing_ok=True)
