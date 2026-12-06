"""设置：输出目录、本地模型、AI 接口、外部工具自检。"""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException

from ... import external_ai, installer, setup_check, tools_check
from ...config import Policy, ollama_url, output_dir, t1_model
from ...db import Db
from ..deps import get_db, get_root
from ..schemas import AISettingsRequest, InstallRequest, SettingsRequest

router = APIRouter(prefix="/api", tags=["settings"])


@router.get("/settings")
def get_settings(db: Db = Depends(get_db), root: Path = Depends(get_root)) -> dict:
    return {
        "output_dir": db.get_setting("output_dir", str(output_dir(root))),
        "t1_enabled": db.get_setting("t1_enabled", "1") == "1",
        "export_write_file": db.get_setting("export_write_file", "0") == "1",
        "ollama_url": ollama_url(),
        "t1_model": t1_model(),
        "policy": Policy().as_dict(),
    }


@router.put("/settings")
def update_settings(
    request: SettingsRequest,
    db: Db = Depends(get_db),
    root: Path = Depends(get_root),
) -> dict:
    if request.output_dir is not None:
        target = Path(request.output_dir)
        if not target.is_absolute():
            raise HTTPException(status_code=400, detail="输出目录必须是绝对路径")
        db.set_setting("output_dir", str(target))
    if request.t1_enabled is not None:
        db.set_setting("t1_enabled", "1" if request.t1_enabled else "0")
    if request.export_write_file is not None:
        db.set_setting("export_write_file", "1" if request.export_write_file else "0")
    return get_settings(db, root)


@router.get("/tools")
def tools() -> dict:
    return tools_check.status()


@router.get("/setup")
def setup(db: Db = Depends(get_db)) -> dict:
    return setup_check.status(db)


@router.post("/setup/install")
def install_component(request: InstallRequest) -> dict:
    """一键安装可选组件；返回后台任务，前端轮询 /api/tasks/{id} 看进度。"""
    try:
        return installer.start(request.component)
    except installer.InstallError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/ai/settings")
def get_ai_settings(db: Db = Depends(get_db)) -> dict:
    cfg = external_ai.config(db)
    cfg["key_from_env"] = bool(os.environ.get("INFOSORT_AI_API_KEY"))
    return cfg


@router.put("/ai/settings")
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
