"""运行：估算 → 拦截 → 批量生成 Markdown。"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query

from ...config import Policy
from ...db import Db
from ...policy import PolicyError
from ...service import execute_run, plan
from ...text import human_duration
from ..deps import get_db, get_root, items_by_ids, output_root
from ..schemas import EstimateRequest, RunRequest

router = APIRouter(prefix="/api", tags=["runs"])


@router.post("/estimate")
def run_estimate(request: EstimateRequest, db: Db = Depends(get_db)) -> dict:
    items = items_by_ids(db, request.item_ids)
    est, decision = plan(db, items, Policy(), style=request.style, t1_enabled=request.t1)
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


@router.post("/runs")
def create_run(
    request: RunRequest,
    db: Db = Depends(get_db),
    root: Path = Depends(get_root),
) -> dict:
    items = items_by_ids(db, request.item_ids)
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
            out_root=output_root(db, root),
            theme=request.theme,
            t1=request.t1,
            policy=policy,
            confirmed=True,
            selection={
                "mode": "items",
                "item_ids": request.item_ids,
                "description": f"Web 勾选 {len(items)} 条",
            },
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


@router.get("/runs")
def list_runs(limit: int = Query(default=20, ge=1, le=100), db: Db = Depends(get_db)) -> dict:
    rows = db.conn.execute(
        "SELECT id, status, started_at, finished_at, selection_json, error FROM runs"
        " ORDER BY started_at DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return {"items": [dict(row) for row in rows]}
