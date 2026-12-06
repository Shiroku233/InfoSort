from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from infosort.web import create_app


def _client(work_dir: Path) -> TestClient:
    return TestClient(create_app(work_dir / "data"))


def test_health(work_dir: Path) -> None:
    response = _client(work_dir).get("/api/health")
    assert response.status_code == 200
    assert response.json()["ok"] is True


def test_ui_served_when_built(work_dir: Path) -> None:
    dist = Path(__file__).resolve().parents[1] / "frontend" / "dist" / "index.html"
    if not dist.exists():
        pytest.skip("前端未构建（cd frontend && npm run build）")
    response = _client(work_dir).get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "InfoSort" in response.text


def test_import_preview_and_commit(work_dir: Path, bili_json: Path) -> None:
    client = _client(work_dir)
    preview = client.post("/api/import/preview", json={"path": str(bili_json)})
    assert preview.status_code == 200
    body = preview.json()
    assert body["total"] == 2
    assert body["source_tool"] == "BiliShelf"
    assert body["items"][0]["title"]

    imported = client.post("/api/import", json={"path": str(bili_json)})
    assert imported.status_code == 200
    assert imported.json()["created"] == 2

    listing = client.get("/api/items")
    assert listing.status_code == 200
    assert listing.json()["count"] == 2


def test_delete_item_removes_related_data(work_dir: Path, bili_json: Path) -> None:
    from infosort.db import Db

    client = _client(work_dir)
    client.post("/api/import", json={"path": str(bili_json)})
    item_id = client.get("/api/items").json()["items"][0]["id"]

    db = Db(work_dir / "data" / "infosort.db")
    db.set_text(item_id, "subtitle", "测试字幕")
    db.conn.execute(
        "INSERT INTO segments(item_id, seq, start_ms, end_ms, text) VALUES (?,?,?,?,?)",
        (item_id, 0, 0, 1000, "测试字幕"),
    )
    db.save_note(item_id, "raw", "# 笔记", {})
    db.set_media_path(item_id, str(work_dir / "source.mp4"))
    db.index_item(item_id, "测试条目", "测试字幕")
    db.conn.commit()
    db.close()

    response = client.delete(f"/api/items/{item_id}")
    assert response.status_code == 200
    assert response.json()["deleted"] is True
    assert client.get(f"/api/items/{item_id}").status_code == 404
    assert client.delete(f"/api/items/{item_id}").status_code == 404
    assert client.get("/api/items").json()["count"] == 1

    db = Db(work_dir / "data" / "infosort.db")
    for table in ("texts", "segments", "media_files", "notes", "summaries", "items_fts"):
        count = db.conn.execute(
            f"SELECT COUNT(*) AS n FROM {table} WHERE item_id=?", (item_id,)
        ).fetchone()["n"]
        assert count == 0, table
    db.close()


def test_estimate_and_run_writes_md(work_dir: Path, bili_json: Path) -> None:
    client = _client(work_dir)
    client.post("/api/import", json={"path": str(bili_json)})
    item_id = client.get("/api/items").json()["items"][0]["id"]

    estimate = client.post("/api/estimate", json={"item_ids": [item_id], "style": "standard"})
    assert estimate.status_code == 200
    assert estimate.json()["decision"]["ok"] is True
    assert estimate.json()["estimate"]["count"] == 1

    run = client.post("/api/runs", json={"item_ids": [item_id], "style": "standard"})
    assert run.status_code == 200
    paths = run.json()["paths"]
    assert len(paths) == 1
    assert Path(paths[0]).exists()
    assert "## 核心要点" in Path(paths[0]).read_text(encoding="utf-8")


def test_run_blocked_by_limit(work_dir: Path) -> None:
    client = _client(work_dir)
    payload = {
        "platform": "bilibili",
        "items": [
            {
                "platform_item_id": f"BV{i:010d}",
                "url": f"https://www.bilibili.com/video/BV{i:010d}",
                "title": f"条目 {i}",
                "duration_sec": 60,
            }
            for i in range(25)
        ],
    }
    path = work_dir / "many.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    assert client.post("/api/import", json={"path": str(path)}).json()["created"] == 25
    ids = [row["id"] for row in client.get("/api/items?limit=30").json()["items"]]
    response = client.post("/api/runs", json={"item_ids": ids, "style": "standard"})
    assert response.status_code == 409
    assert any("最多 20 条" in error for error in response.json()["detail"]["errors"])


def test_settings_roundtrip(work_dir: Path) -> None:
    client = _client(work_dir)
    current = client.get("/api/settings").json()
    assert current["t1_enabled"] is True  # 默认开：装了 Ollama 就该用 T1，不可用会降级
    target = (work_dir / "custom-out").resolve()
    updated = client.put("/api/settings", json={"output_dir": str(target), "t1_enabled": True})
    assert updated.json()["output_dir"] == str(target)
    assert updated.json()["t1_enabled"] is True


def test_tools_endpoint(work_dir: Path) -> None:
    body = _client(work_dir).get("/api/tools").json()
    assert set(body) >= {"yt_dlp", "ffmpeg", "ffprobe", "hints"}
    assert "found" in body["yt_dlp"]


def test_import_selected_subset(work_dir: Path, bili_json: Path) -> None:
    client = _client(work_dir)
    preview = client.post("/api/import/preview", json={"path": str(bili_json)}).json()
    items = preview["items"]
    assert items and "index" in items[0]
    selected = [items[0]["index"]]
    response = client.post("/api/import", json={"path": str(bili_json), "selected": selected})
    assert response.status_code == 200
    assert response.json()["created"] == 1
    assert len(client.get("/api/items").json()["items"]) == 1


def test_missing_item_returns_404(work_dir: Path) -> None:
    client = _client(work_dir)
    assert client.get("/api/items/nope").status_code == 404
    assert client.post("/api/runs", json={"item_ids": ["nope"]}).status_code == 404


def test_setup_reports_checked_at(work_dir: Path, monkeypatch) -> None:
    """「重新检测」必须有可展示的时间戳；Ollama 未连接时也要给出明确状态。"""
    from infosort import setup_check

    tools = {
        "yt_dlp": {"found": False, "path": "", "version": ""},
        "ffmpeg": {"found": False, "path": "", "version": ""},
        "ffprobe": {"found": False, "path": "", "version": ""},
        "hints": {},
    }
    monkeypatch.setattr(setup_check, "tools_status", lambda: tools)
    monkeypatch.setattr(setup_check, "_chrome", lambda: "")
    monkeypatch.setattr(setup_check, "_ollama", lambda: (False, "未连接 Ollama", [], False))
    monkeypatch.setattr(setup_check, "asr_model", lambda: "medium")
    monkeypatch.setattr(setup_check, "asr_dir", lambda: work_dir / "models")

    body = _client(work_dir).get("/api/setup").json()
    assert body["checked_at"]
    assert body["ollama_models"] == []
    ollama = next(item for item in body["items"] if item["key"] == "ollama")
    assert ollama["ok"] is False
    assert "Ollama" in ollama["detail"]


def test_install_component_validates_and_returns_task(work_dir: Path, monkeypatch) -> None:
    from infosort import installer

    client = _client(work_dir)
    assert client.post("/api/setup/install", json={"component": "nope"}).status_code == 422

    monkeypatch.setattr(
        installer,
        "start",
        lambda component: {"id": "task-1", "component": component, "status": "running"},
    )
    response = client.post("/api/setup/install", json={"component": "yt-dlp"})
    assert response.status_code == 200
    assert response.json()["component"] == "yt-dlp"


def test_install_component_busy_returns_409(work_dir: Path, monkeypatch) -> None:
    from infosort import installer

    def busy(component: str) -> dict:
        raise installer.InstallError("已有安装任务在进行，请等它完成")

    monkeypatch.setattr(installer, "start", busy)
    response = _client(work_dir).post("/api/setup/install", json={"component": "yt-dlp"})
    assert response.status_code == 409
    assert "已有安装任务" in response.json()["detail"]
