"""轻量后台任务：ASR/抽帧这类几十秒到几分钟的操作，给 Web UI 轮询用。"""

from __future__ import annotations

import secrets
import threading
import traceback
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="infosort-task")
_LOCK = threading.Lock()
_TASKS: dict[str, dict] = {}


def submit(kind: str, item_id: str, fn: Callable[[], dict], title: str = "") -> dict:
    task_id = secrets.token_hex(6)
    task = {
        "id": task_id,
        "kind": kind,
        "item_id": item_id,
        "title": title,
        "status": "running",
        "message": "",
        "result": None,
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }
    with _LOCK:
        _TASKS[task_id] = task
        _trim()
    _EXECUTOR.submit(_run, task_id, fn)
    return dict(task)


def _run(task_id: str, fn: Callable[[], dict]) -> None:
    try:
        result = fn()
        with _LOCK:
            _TASKS[task_id].update(status="done", message="完成", result=result)
    except Exception as exc:  # noqa: BLE001 - 任务失败要回传给 UI
        with _LOCK:
            _TASKS[task_id].update(
                status="error",
                message=str(exc),
                result={"traceback": traceback.format_exc(limit=3)},
            )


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
