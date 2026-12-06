"""笔记：本地初稿、AI 精修、导出与追问。"""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from ... import external_ai, log, tasks
from ...config import Policy, db_path
from ...db import Db
from ...service import build_raw, export_note, plan, process_note
from ...writer import build_filename
from ..deps import get_db, get_root, items_by_ids, output_root
from ..schemas import ChatRequest, ExportRequest, ProcessRequest, RawRequest, ZipRequest

router = APIRouter(prefix="/api", tags=["notes"])


@router.post("/raw")
def create_raw(
    request: RawRequest,
    db: Db = Depends(get_db),
    root: Path = Depends(get_root),
) -> dict:
    items = items_by_ids(db, request.item_ids)
    est, decision = plan(
        db, items, Policy(), style=request.style, t1_enabled=request.t1, confirm=True
    )
    if not decision.ok:
        raise HTTPException(
            status_code=409,
            detail={"errors": decision.errors, "warnings": decision.warnings},
        )
    out_root = output_root(db, root)
    results = []
    errors = []
    for item in items:
        try:
            result = build_raw(
                db,
                item,
                style=request.style,
                t1=request.t1,
                include_frames=request.include_frames,
                out_root=out_root,
            )
            results.append({"item_id": item["id"], "title": item["title"], **result["meta"]})
        except Exception as exc:  # noqa: BLE001 - 单条失败不影响其他条目
            errors.append(f"{item['title'][:30]}：{exc}")
    return {"items": results, "errors": errors, "estimate": est.as_dict()}


@router.get("/notes/{item_id}")
def get_notes(item_id: str, db: Db = Depends(get_db)) -> dict:
    if db.get_item(item_id) is None:
        raise HTTPException(status_code=404, detail="条目不存在")
    notes = db.list_notes(item_id)
    payload = {}
    for kind, row in notes.items():
        payload[kind] = {
            "content": row["content"],
            "meta": json.loads(row["meta_json"] or "{}"),
            "updated_at": row["updated_at"],
        }
    return {"item_id": item_id, "notes": payload}


@router.post("/chat")
def chat(request: ChatRequest, db: Db = Depends(get_db)) -> dict:
    item = db.get_item(request.item_id)
    note = db.get_note(request.item_id, request.kind)
    if item is None:
        raise HTTPException(status_code=404, detail="条目不存在")
    if note is None:
        raise HTTPException(status_code=404, detail="还没有可追问的笔记")
    if not external_ai.configured(db):
        raise HTTPException(
            status_code=400,
            detail="AI 接口未配置：先在设置里填 base_url / model / Key",
        )
    messages = [{"role": message.role, "content": message.content} for message in request.messages]
    question = next(
        (message["content"] for message in reversed(messages) if message["role"] == "user"),
        "",
    )
    if not question.strip():
        raise HTTPException(status_code=400, detail="问题不能为空")
    cfg = external_ai.config(db)
    try:
        answer = external_ai.chat_with_config(
            question,
            note["content"],
            base_url=cfg["base_url"],
            model=cfg["model"],
            key=external_ai.api_key(db),
            quote=request.quote,
            history=[m for m in messages if m["content"] != question][-12:],
            max_tokens=cfg["max_tokens"],
        )
    except external_ai.ExternalAIError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return {"answer": answer, "model": cfg["model"]}


@router.post("/notes/{item_id}/process")
def start_process(
    item_id: str,
    request: ProcessRequest,
    db: Db = Depends(get_db),
    root: Path = Depends(get_root),
) -> dict:
    item = db.get_item(item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="条目不存在")
    if not external_ai.configured(db):
        raise HTTPException(status_code=400, detail="外部 AI 未配置：先填 base_url / model / key")

    def run_process() -> dict:
        # 任务线程不能用请求作用域的 db（请求结束就会被关掉）
        worker = Db(db_path(root))
        try:
            return process_note(worker, item_id, include_transcript=request.include_transcript)
        finally:
            worker.close()

    return tasks.submit("process", item_id, run_process, title=item["title"] or "")


@router.post("/notes/{item_id}/export")
def do_export(
    item_id: str,
    request: ExportRequest,
    db: Db = Depends(get_db),
    root: Path = Depends(get_root),
) -> dict:
    try:
        path = export_note(db, item_id, request.kind, output_root(db, root))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"item_id": item_id, "kind": request.kind, "path": str(path)}


@router.get("/notes/{item_id}/download")
def download_note(
    item_id: str,
    kind: Literal["raw", "processed"] = Query(default="raw"),
    db: Db = Depends(get_db),
    root: Path = Depends(get_root),
) -> Response:
    item = db.get_item(item_id)
    note = db.get_note(item_id, kind)
    if item is None:
        raise HTTPException(status_code=404, detail="条目不存在")
    if note is None:
        raise HTTPException(
            status_code=404,
            detail=f"还没有{('初稿' if kind == 'raw' else '精修稿')}",
        )
    filename = build_filename(item)
    if db.get_setting("export_write_file", "0") == "1":
        try:
            export_note(db, item_id, kind, output_root(db, root))
        except Exception:  # noqa: BLE001 - 写盘失败不影响浏览器下载
            log.get_logger().exception("同时写入输出目录失败")
    headers = {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"}
    return Response(
        note["content"],
        media_type="text/markdown; charset=utf-8",
        headers=headers,
    )


@router.post("/notes/download-zip")
def download_zip(request: ZipRequest, db: Db = Depends(get_db)) -> Response:
    buffer = io.BytesIO()
    used: set[str] = set()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for entry in request.items:
            item = db.get_item(entry.item_id)
            note = db.get_note(entry.item_id, entry.kind)
            if item is None or note is None:
                continue
            name = build_filename(item)
            if name in used:
                stem = name[:-3]
                name = f"{stem}-{len(used)}.md"
            used.add(name)
            archive.writestr(name, note["content"])
    if not used:
        raise HTTPException(status_code=404, detail="没有可导出的笔记")
    headers = {"Content-Disposition": "attachment; filename*=UTF-8''InfoSort-notes.zip"}
    return Response(buffer.getvalue(), media_type="application/zip", headers=headers)
