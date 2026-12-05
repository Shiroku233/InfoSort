"""本地 Web API（只绑 127.0.0.1，单用户，无登录）：导入/库/估算/运行/设置。"""

from __future__ import annotations

import io
import json
import os
import shutil
import uuid
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import Literal
from urllib.parse import quote

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__, external_ai, importers, log, media, setup_check, tasks, tools_check
from .config import Policy, data_root, db_path, frontend_dist, ollama_url, output_dir, t1_model
from .db import Db
from .ingest import ingest
from .policy import PolicyError
from .service import build_raw, execute_run, export_note, plan, process_note
from .text import human_duration
from .writer import build_filename

StyleName = Literal["brief", "standard", "digest"]


class ImportPreviewRequest(BaseModel):
    path: str


class ImportRequest(BaseModel):
    path: str
    selected: list[int] | None = None


class EstimateRequest(BaseModel):
    item_ids: list[str] = Field(min_length=1)
    style: StyleName = "standard"
    t1: bool = False


class RunRequest(EstimateRequest):
    theme: str | None = None
    confirm: bool = False


class SettingsRequest(BaseModel):
    output_dir: str | None = None
    t1_enabled: bool | None = None
    export_write_file: bool | None = None


class AsrTaskRequest(BaseModel):
    item_id: str
    force: bool = False


class FramesTaskRequest(BaseModel):
    item_id: str
    count: int = Field(default=4, ge=2, le=12)


class RawRequest(BaseModel):
    item_ids: list[str] = Field(min_length=1)
    style: StyleName = "standard"
    t1: bool = True
    include_frames: bool = False


class ProcessRequest(BaseModel):
    include_transcript: bool = True


class ExportRequest(BaseModel):
    kind: Literal["raw", "processed"]


class ZipItem(BaseModel):
    item_id: str
    kind: Literal["raw", "processed"] = "raw"


class ZipRequest(BaseModel):
    items: list[ZipItem] = Field(min_length=1)


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class ChatRequest(BaseModel):
    item_id: str
    kind: Literal["raw", "processed"] = "processed"
    messages: list[ChatMessage] = Field(default_factory=list, max_length=20)
    quote: str = ""


class AISettingsRequest(BaseModel):
    base_url: str = ""
    model: str = ""
    api_key: str | None = None
    max_tokens: int | None = Field(default=None, ge=0, le=32000)


def create_app(data_dir: str | Path | None = None) -> FastAPI:
    root = (Path(data_dir) if data_dir else data_root()).resolve()
    try:
        log.setup(root)
    except OSError:
        pass
    app = FastAPI(
        title="InfoSort",
        version=__version__,
        description="把已收藏的视频/文章变成可编辑的 Markdown 摘要（本地、单用户）",
    )
    app.state.root = root

    def _clear_session_cache() -> None:
        try:
            cache_db = Db(db_path(root))
            try:
                cache_db.conn.execute("DELETE FROM notes")
                cache_db.conn.commit()
            finally:
                cache_db.close()
        except Exception:  # noqa: BLE001 - 缓存清理失败不阻塞启动/退出
            log.get_logger().exception("清理会话缓存失败")

    @app.on_event("startup")
    def _purge_on_start() -> None:
        _clear_session_cache()

    @app.on_event("shutdown")
    def _purge_on_stop() -> None:
        _clear_session_cache()

    @app.middleware("http")
    async def log_unhandled_errors(request, call_next):  # type: ignore[no-untyped-def]
        try:
            return await call_next(request)
        except Exception as exc:  # noqa: BLE001 - 把 500 变成可读 JSON，方便 UI 排查
            log.get_logger().exception("请求失败：%s %s", request.method, request.url.path)
            return JSONResponse(
                status_code=500,
                content={"detail": f"{type(exc).__name__}: {exc}"},
            )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def _queue_asr(db: Db) -> list[dict]:
        """导入后默认给缺文字条目排队转写（可用 INFOSORT_AUTO_ASR=0 关闭）。"""
        if os.environ.get("INFOSORT_AUTO_ASR", "1") == "0":
            return []
        missing = db.list_items(status="needs_text", limit=50)
        running = {
            task["item_id"]
            for task in tasks.recent(100)
            if task["kind"] == "asr" and task["status"] == "running"
        }
        return [
            tasks.submit(
                "asr",
                row["id"],
                lambda item_id=row["id"]: media.transcribe_item(root, item_id),
                title=row["title"] or "",
            )
            for row in missing
            if row["id"] not in running
        ]

    def get_db() -> Iterator[Db]:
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

    static_dir = frontend_dist()
    has_ui = (static_dir / "index.html").exists()
    if has_ui:
        assets = static_dir / "assets"
        if assets.exists():
            app.mount("/assets", StaticFiles(directory=assets), name="assets")

        @app.get("/", include_in_schema=False)
        def ui_index() -> FileResponse:
            return FileResponse(static_dir / "index.html")
    else:

        @app.get("/")
        def index() -> dict:
            return {
                "app": "InfoSort",
                "version": __version__,
                "data_root": str(root),
                "docs": "/docs",
                "message": "前端未构建：在 frontend/ 下 npm install && npm run build",
                "api": [
                    "/api/health",
                    "/api/items",
                    "/api/import",
                    "/api/import/preview",
                    "/api/estimate",
                    "/api/runs",
                    "/api/settings",
                ],
            }

    @app.get("/api/health")
    def health(db: Db = Depends(get_db)) -> dict:
        total = db.conn.execute("SELECT COUNT(*) AS n FROM items").fetchone()["n"]
        return {"ok": True, "version": __version__, "items": total, "data_root": str(root)}

    @app.get("/api/items")
    def list_items(
        query: str | None = None,
        platform: str | None = None,
        status: str | None = None,
        collection: str | None = None,
        limit: int = Query(default=50, ge=1, le=500),
        offset: int = Query(default=0, ge=0),
        db: Db = Depends(get_db),
    ) -> dict:
        rows = db.list_items(
            query=query,
            platform=platform,
            status=status,
            collection_name=collection,
            limit=limit,
            offset=offset,
        )
        items = []
        out_root = _output_root(db, root)
        for row in rows:
            text = db.get_text(row["id"])
            data = dict(row)
            data["chars"] = text["char_count"] if text else 0
            data["duration_text"] = human_duration(row["duration_sec"])
            data["frames"] = _frames_count(out_root, row["id"])
            data["notes"] = [
                note["kind"] for note in db.conn.execute(
                    "SELECT kind FROM notes WHERE item_id=?", (row["id"],)
                ).fetchall()
            ]
            items.append(data)
        return {"items": items, "count": len(items)}

    @app.get("/api/items/{item_id}")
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

    @app.get("/api/collections")
    def collections(db: Db = Depends(get_db)) -> dict:
        rows = db.conn.execute(
            "SELECT id, platform, name, item_count FROM collections ORDER BY name"
        ).fetchall()
        return {"items": [dict(row) for row in rows]}

    @app.post("/api/import/preview")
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

    @app.post("/api/import")
    def run_import(request: ImportRequest, db: Db = Depends(get_db)) -> dict:
        path = Path(request.path)
        if not path.exists():
            raise HTTPException(status_code=400, detail=f"路径不存在：{request.path}")
        try:
            result = importers.load(path)
            if request.selected is not None:
                wanted = set(request.selected)
                result.items = [
                    item for index, item in enumerate(result.items) if index in wanted
                ]
                if not result.items:
                    raise HTTPException(status_code=400, detail="没有选中任何条目")
            stats = ingest(db, result, path)
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"导入失败：{exc}") from exc
        # 默认行为：导入后自动给缺字幕条目排 ASR 任务（后台）
        asr_tasks = _queue_asr(db)
        return {
            "batch_id": stats.batch_id,
            **stats.as_row(),
            "warnings": stats.warnings,
            "asr_tasks": asr_tasks,
        }

    @app.post("/api/import/upload")
    async def upload_import(
        files: list[UploadFile] = File(...),
        paths: str = Form(default="[]"),
        db: Db = Depends(get_db),
    ) -> dict:
        try:
            relative = json.loads(paths)
            if not isinstance(relative, list):
                relative = []
        except json.JSONDecodeError:
            relative = []
        if not files:
            raise HTTPException(status_code=400, detail="没有收到文件")
        if len(files) > 500:
            raise HTTPException(status_code=413, detail="一次最多 500 个文件")
        temp = root / "tmp" / "uploads" / uuid.uuid4().hex
        temp.mkdir(parents=True, exist_ok=True)
        total = 0
        try:
            for index, upload in enumerate(files):
                raw_name = str(relative[index]) if index < len(relative) else (upload.filename or "file")
                parts = [part for part in Path(raw_name).parts if part not in {"..", ".", "/", "\\"}]
                if not parts:
                    continue
                target = temp.joinpath(*parts)
                data = await upload.read()
                total += len(data)
                if total > 300 * 1024 * 1024:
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
            "asr_tasks": _queue_asr(db),
        }

    @app.post("/api/estimate")
    def run_estimate(request: EstimateRequest, db: Db = Depends(get_db)) -> dict:
        items = _items_by_ids(db, request.item_ids)
        est, decision = plan(
            db, items, Policy(), style=request.style, t1_enabled=request.t1
        )
        return {
            "estimate": est.as_dict(),
            "decision": {
                "ok": decision.ok,
                "needs_confirm": decision.needs_confirm,
                "errors": decision.errors,
                "warnings": decision.warnings,
            },
            "duration_text": human_duration(est.total_duration_sec),
        }

    @app.post("/api/runs")
    def create_run(request: RunRequest, db: Db = Depends(get_db)) -> dict:
        items = _items_by_ids(db, request.item_ids)
        policy = Policy()
        _, decision = plan(
            db,
            items,
            policy,
            style=request.style,
            t1_enabled=request.t1,
            confirm=request.confirm,
        )
        if not decision.ok:
            raise HTTPException(
                status_code=409,
                detail={
                    "errors": decision.errors,
                    "warnings": decision.warnings,
                    "needs_confirm": decision.needs_confirm,
                },
            )
        try:
            outcome = execute_run(
                db,
                items,
                style=request.style,
                out_root=_output_root(db, root),
                theme=request.theme,
                t1=request.t1,
                policy=policy,
                confirmed=True,
                selection={"mode": "items", "item_ids": request.item_ids,
                           "description": f"Web 勾选 {len(items)} 条"},
            )
        except PolicyError as exc:
            raise HTTPException(status_code=409, detail={"errors": [str(exc)]}) from exc
        return {
            "run_id": outcome.run_id,
            "paths": [str(path) for path in outcome.paths],
            "elapsed_ms": outcome.elapsed_ms,
            "count": len(outcome.paths),
            "t1_available": outcome.t1_available,
            "t1_used": outcome.t1_used,
            "t1_fallback": outcome.t1_fallback,
        }

    @app.get("/api/runs")
    def list_runs(limit: int = Query(default=20, ge=1, le=100), db: Db = Depends(get_db)) -> dict:
        rows = db.conn.execute(
            "SELECT id, status, started_at, finished_at, selection_json, error FROM runs"
            " ORDER BY started_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return {"items": [dict(row) for row in rows]}

    @app.get("/api/settings")
    def get_settings(db: Db = Depends(get_db)) -> dict:
        return {
            "output_dir": db.get_setting("output_dir", str(output_dir(root))),
            "t1_enabled": db.get_setting("t1_enabled", "1") == "1",
            "export_write_file": db.get_setting("export_write_file", "0") == "1",
            "ollama_url": ollama_url(),
            "t1_model": t1_model(),
            "policy": Policy().as_dict(),
        }

    @app.put("/api/settings")
    def update_settings(request: SettingsRequest, db: Db = Depends(get_db)) -> dict:
        if request.output_dir is not None:
            target = Path(request.output_dir)
            if not target.is_absolute():
                raise HTTPException(status_code=400, detail="输出目录必须是绝对路径")
            db.set_setting("output_dir", str(target))
        if request.t1_enabled is not None:
            db.set_setting("t1_enabled", "1" if request.t1_enabled else "0")
        if request.export_write_file is not None:
            db.set_setting("export_write_file", "1" if request.export_write_file else "0")
        return get_settings(db)

    @app.get("/api/stats")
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

    @app.post("/api/tasks/asr")
    def start_asr(request: AsrTaskRequest, db: Db = Depends(get_db)) -> dict:
        row = db.get_item(request.item_id)
        if row is None:
            raise HTTPException(status_code=404, detail="条目不存在")
        return tasks.submit(
            "asr",
            request.item_id,
            lambda: media.transcribe_item(root, request.item_id, force=request.force),
            title=row["title"] or "",
        )

    @app.post("/api/tasks/frames")
    def start_frames(request: FramesTaskRequest, db: Db = Depends(get_db)) -> dict:
        row = db.get_item(request.item_id)
        if row is None:
            raise HTTPException(status_code=404, detail="条目不存在")
        return tasks.submit(
            "frames",
            request.item_id,
            lambda: media.extract_frames(root, request.item_id, request.count),
            title=row["title"] or "",
        )

    @app.get("/api/tasks/{task_id}")
    def get_task(task_id: str) -> dict:
        task = tasks.get(task_id)
        if task is None:
            raise HTTPException(status_code=404, detail="任务不存在")
        return task

    @app.get("/api/tasks")
    def list_tasks() -> dict:
        return {"items": tasks.recent()}

    @app.post("/api/raw")
    def create_raw(request: RawRequest, db: Db = Depends(get_db)) -> dict:
        items = _items_by_ids(db, request.item_ids)
        est, decision = plan(
            db, items, Policy(), style=request.style, t1_enabled=request.t1, confirm=True
        )
        if not decision.ok:
            raise HTTPException(
                status_code=409,
                detail={"errors": decision.errors, "warnings": decision.warnings},
            )
        out_root = _output_root(db, root)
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

    @app.get("/api/notes/{item_id}")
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

    @app.post("/api/chat")
    def chat(request: ChatRequest, db: Db = Depends(get_db)) -> dict:
        item = db.get_item(request.item_id)
        note = db.get_note(request.item_id, request.kind)
        if item is None:
            raise HTTPException(status_code=404, detail="条目不存在")
        if note is None:
            raise HTTPException(status_code=404, detail="还没有可追问的笔记")
        if not external_ai.configured(db):
            raise HTTPException(status_code=400, detail="AI 接口未配置：先在设置里填 base_url / model / Key")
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

    @app.post("/api/notes/{item_id}/process")
    def start_process(
        item_id: str, request: ProcessRequest, db: Db = Depends(get_db)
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
                return process_note(
                    worker, item_id, include_transcript=request.include_transcript
                )
            finally:
                worker.close()

        return tasks.submit(
            "process",
            item_id,
            run_process,
            title=item["title"] or "",
        )

    @app.post("/api/notes/{item_id}/export")
    def do_export(item_id: str, request: ExportRequest, db: Db = Depends(get_db)) -> dict:
        try:
            path = export_note(db, item_id, request.kind, _output_root(db, root))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"item_id": item_id, "kind": request.kind, "path": str(path)}

    @app.get("/api/notes/{item_id}/download")
    def download_note(
        item_id: str,
        kind: Literal["raw", "processed"] = Query(default="raw"),
        db: Db = Depends(get_db),
    ) -> Response:
        item = db.get_item(item_id)
        note = db.get_note(item_id, kind)
        if item is None:
            raise HTTPException(status_code=404, detail="条目不存在")
        if note is None:
            raise HTTPException(status_code=404, detail=f"还没有{('初稿' if kind == 'raw' else '精修稿')}")
        filename = build_filename(item)
        if db.get_setting("export_write_file", "0") == "1":
            try:
                export_note(db, item_id, kind, _output_root(db, root))
            except Exception:  # noqa: BLE001 - 写盘失败不影响浏览器下载
                log.get_logger().exception("同时写入输出目录失败")
        headers = {
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"
        }
        return Response(
            note["content"],
            media_type="text/markdown; charset=utf-8",
            headers=headers,
        )

    @app.post("/api/notes/download-zip")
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
        headers = {
            "Content-Disposition": "attachment; filename*=UTF-8''InfoSort-notes.zip"
        }
        return Response(
            buffer.getvalue(), media_type="application/zip", headers=headers
        )

    @app.get("/api/tools")
    def tools() -> dict:
        return tools_check.status()

    @app.get("/api/setup")
    def setup(db: Db = Depends(get_db)) -> dict:
        return setup_check.status(db)

    @app.get("/api/ai/settings")
    def get_ai_settings(db: Db = Depends(get_db)) -> dict:
        cfg = external_ai.config(db)
        cfg["key_from_env"] = bool(os.environ.get("INFOSORT_AI_API_KEY"))
        return cfg

    @app.put("/api/ai/settings")
    def update_ai_settings(request: AISettingsRequest, db: Db = Depends(get_db)) -> dict:
        base_url = request.base_url.strip()
        if base_url and not base_url.startswith(("http://", "https://")):
            raise HTTPException(status_code=400, detail="base_url 必须以 http(s):// 开头")
        db.set_setting("ai_base_url", base_url)
        db.set_setting("ai_model", request.model.strip())
        if request.max_tokens is not None:
            db.set_setting("ai_max_tokens", str(request.max_tokens))
        if request.api_key is not None:
            db.set_setting("ai_api_key", request.api_key.strip())
        return get_ai_settings(db)

    @app.get("/api/files/assets/{sid}/{name}")
    def asset_file(sid: str, name: str, db: Db = Depends(get_db)) -> FileResponse:
        base = (_output_root(db, root) / "assets" / sid).resolve()
        path = (base / name).resolve()
        if not path.is_relative_to(base) or not path.is_file():
            raise HTTPException(status_code=404, detail="文件不存在")
        return FileResponse(path)

    return app


def _items_by_ids(db: Db, item_ids: list[str]) -> list:
    items = []
    missing = []
    for item_id in item_ids:
        row = db.get_item(item_id)
        if row is None:
            missing.append(item_id)
        else:
            items.append(row)
    if missing:
        raise HTTPException(status_code=404, detail=f"找不到条目：{', '.join(missing)}")
    return items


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


def _output_root(db: Db, root: Path) -> Path:
    stored = db.get_setting("output_dir")
    return Path(stored) if stored else output_dir(root)


def _frames_count(out_root: Path, item_id: str) -> int:
    asset_dir = Path(out_root) / "assets" / item_id[-8:].lower()
    return len(list(asset_dir.glob("shot-*.*"))) if asset_dir.is_dir() else 0
