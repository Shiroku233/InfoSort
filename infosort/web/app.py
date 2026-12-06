"""FastAPI 应用装配：生命周期、中间件、静态 UI、路由注册。"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .. import __version__, log
from ..config import data_root, db_path, frontend_dist
from ..db import Db
from .deps import get_db, get_root
from .routers import ROUTERS

DEV_ORIGINS = ["http://127.0.0.1:5173", "http://localhost:5173"]


def create_app(data_dir: str | Path | None = None) -> FastAPI:
    root = (Path(data_dir) if data_dir else data_root()).resolve()
    try:
        log.setup(root)
    except OSError:
        pass

    def clear_session_cache() -> None:
        """会话缓存（raw/processed 笔记）只在本次服务运行内有效。"""
        try:
            cache_db = Db(db_path(root))
            try:
                cache_db.conn.execute("DELETE FROM notes")
                cache_db.conn.commit()
            finally:
                cache_db.close()
        except Exception:  # noqa: BLE001 - 缓存清理失败不阻塞启动/退出
            log.get_logger().exception("清理会话缓存失败")

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        clear_session_cache()
        yield
        clear_session_cache()

    app = FastAPI(
        title="InfoSort",
        version=__version__,
        description="把已收藏的视频/文章变成可编辑的 Markdown 摘要（本地、单用户）",
        lifespan=lifespan,
    )
    app.state.root = root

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
        allow_origins=DEV_ORIGINS,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    _mount_ui(app)
    for router in ROUTERS:
        app.include_router(router)

    @app.get("/api/health")
    def health(db: Db = Depends(get_db), root: Path = Depends(get_root)) -> dict:
        total = db.conn.execute("SELECT COUNT(*) AS n FROM items").fetchone()["n"]
        return {"ok": True, "version": __version__, "items": total, "data_root": str(root)}

    return app


def _mount_ui(app: FastAPI) -> None:
    """有构建产物就把前端挂到 /，否则在根路径返回 JSON 指路。"""
    static_dir = frontend_dist()
    has_ui = (static_dir / "index.html").exists()
    if not has_ui:

        @app.get("/")
        def index() -> dict:
            return {
                "app": "InfoSort",
                "version": __version__,
                "data_root": str(app.state.root),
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

        return

    assets = static_dir / "assets"
    if assets.exists():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")

    @app.get("/", include_in_schema=False)
    def ui_index() -> FileResponse:
        return FileResponse(static_dir / "index.html")
