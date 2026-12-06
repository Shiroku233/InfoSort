"""processed 任务必须在任务线程里开自己的 DB，不能用请求作用域的连接。"""

from __future__ import annotations

import time
from pathlib import Path

from fastapi.testclient import TestClient

from infosort import external_ai
from infosort.web import create_app


def test_process_task_opens_own_db(work_dir: Path, bili_json: Path, monkeypatch) -> None:
    monkeypatch.setattr(
        external_ai,
        "expand",
        lambda *args, **kwargs: "# 外部 AI 教学稿\n\n内容",
    )
    client = TestClient(create_app(work_dir / "data"))
    assert client.post("/api/import", json={"path": str(bili_json)}).status_code == 200
    items = client.get("/api/items").json()["items"]
    item = next(row for row in items if row["chars"] > 0)
    assert (
        client.post(
            "/api/raw",
            json={"item_ids": [item["id"]], "style": "standard", "t1": False},
        ).status_code
        == 200
    )
    client.put(
        "/api/ai/settings",
        json={"base_url": "https://example.com/v1", "model": "m", "api_key": "k"},
    )
    task = client.post(f"/api/notes/{item['id']}/process", json={}).json()
    deadline = time.time() + 5
    status = "running"
    while time.time() < deadline:
        status = client.get(f"/api/tasks/{task['id']}").json()["status"]
        if status != "running":
            break
        time.sleep(0.05)
    assert status == "done", client.get(f"/api/tasks/{task['id']}").json()
    notes = client.get(f"/api/notes/{item['id']}").json()["notes"]
    assert "processed" in notes
