"""轻量后台任务：ASR / 抽帧 / 精修 / 组件安装，给 Web UI 轮询用。"""

from __future__ import annotations

import secrets
import threading
import traceback
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

Progress = Callable[[str, int | None], None]

_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="infosort-task")
_LOCK = threading.Lock()
_TASKS: dict[str, dict] = {}


def submit(kind: str, item_id: str, fn: Callable[[], dict], title: str = "") -> dict:
    task_id, task = _new_task(kind, item_id, title)
    _EXECUTOR.submit(_run, task_id, fn)
    return task


def submit_with_progress(
    kind: str,
    item_id: str,
    fn: Callable[[Progress], dict],
    title: str = "",
) -> dict:
    """带进度的后台任务：fn 通过 report(message, percent) 回报状态。"""
    task_id, task = _new_task(kind, item_id, title)
    _EXECUTOR.submit(_run_with_progress, task_id, fn)
    return task


def _new_task(kind: str, item_id: str, title: str) -> tuple[str, dict]:
    task_id = secrets.token_hex(6)
    task = {
        "id": task_id,
        "kind": kind,
        "item_id": item_id,
        "title": title,
        "status": "running",
        "message": "",
        "progress": None,
        "result": None,
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }
    with _LOCK:
        _TASKS[task_id] = task
        _trim()
    return task_id, dict(task)


def _run(task_id: str, fn: Callable[[], dict]) -> None:
    try:
        result = fn()
        with _LOCK:
            _TASKS[task_id].update(status="done", message="完成", result=result, progress=100)
    except Exception as exc:  # noqa: BLE001 - 任务失败要回传给 UI
        with _LOCK:
            _TASKS[task_id].update(
                status="error",
                message=str(exc),
                result={"traceback": traceback.format_exc(limit=3)},
            )


def _run_with_progress(task_id: str, fn: Callable[[Progress], dict]) -> None:
    def report(message: str, percent: int | None = None) -> None:
        _update(task_id, message, percent)

    try:
        result = fn(report)
        with _LOCK:
            _TASKS[task_id].update(status="done", message="完成", result=result, progress=100)
    except Exception as exc:  # noqa: BLE001
        with _LOCK:
            _TASKS[task_id].update(
                status="error",
                message=str(exc),
                result={"traceback": traceback.format_exc(limit=3)},
            )


def _update(task_id: str, message: str, percent: int | None = None) -> None:
    with _LOCK:
        task = _TASKS.get(task_id)
        if task is None:
            return
        task["message"] = message
        if percent is not None:
            task["progress"] = max(0, min(100, int(percent)))


def get(task_id: str) -> dict | None:
    with _LOCK:
        task = _TASKS.get(task_id)
        return dict(task) if task else None


def recent(limit: int = 20) -> list[dict]:
    with _LOCK:
        return [dict(task) for task in list(_TASKS.values())[-limit:]][::-1]


def _trim(limit: int = 100) -> None:
    if len(_TASKS) <= limit:
        return
    for key in list(_TASKS)[: len(_TASKS) - limit]:
        _TASKS.pop(key, None)
