"""RAW/processed 缓存、导出与通用外部 AI 接口。"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from infosort import external_ai
from infosort.api import create_app
from infosort.db import Db


def _client(work_dir: Path) -> TestClient:
    return TestClient(create_app(work_dir / "data"))


def _ready_item(client: TestClient) -> dict:
    items = client.get("/api/items").json()["items"]
    return next(item for item in items if item["chars"] > 0)


def test_raw_notes_export(work_dir: Path, bili_json: Path) -> None:
    client = _client(work_dir)
    assert client.post("/api/import", json={"path": str(bili_json)}).status_code == 200
    item = _ready_item(client)

    raw = client.post(
        "/api/raw",
        json={"item_ids": [item["id"]], "style": "standard", "t1": False},
    )
    assert raw.status_code == 200
    assert raw.json()["items"], raw.text

    notes = client.get(f"/api/notes/{item['id']}").json()["notes"]
    assert "raw" in notes
    assert notes["raw"]["content"].startswith("---")

    exported = client.post(
        f"/api/notes/{item['id']}/export", json={"kind": "raw"}
    )
    assert exported.status_code == 200
    assert Path(exported.json()["path"]).exists()


def test_upload_import(work_dir: Path, bili_json: Path) -> None:
    client = _client(work_dir)
    payload = bili_json.read_bytes()
    response = client.post(
        "/api/import/upload",
        files={"files": ("bili.json", payload, "application/json")},
        data={"paths": json.dumps(["bili.json"])},
    )
    assert response.status_code == 200, response.text
    assert response.json()["created"] == 2


def test_session_cache_purged_on_startup(work_dir: Path, bili_json: Path) -> None:
    data_dir = work_dir / "data"
    db = Db(data_dir / "infosort.db")
    db.save_note("fake-item", "raw", "# stale", {})
    db.close()
    with TestClient(create_app(data_dir)) as client:
        client.get("/api/health")  # 触发 startup
    db = Db(data_dir / "infosort.db")
    try:
        assert db.get_note("fake-item", "raw") is None
    finally:
        db.close()


def test_download_note_and_zip(work_dir: Path, bili_json: Path) -> None:
    client = _client(work_dir)
    assert client.post("/api/import", json={"path": str(bili_json)}).status_code == 200
    item = _ready_item(client)
    client.post(
        "/api/raw", json={"item_ids": [item["id"]], "style": "standard", "t1": False}
    )
    single = client.get(f"/api/notes/{item['id']}/download?kind=raw")
    assert single.status_code == 200
    assert "attachment" in single.headers["content-disposition"]
    assert single.text.startswith("---")

    archive = client.post(
        "/api/notes/download-zip",
        json={"items": [{"item_id": item["id"], "kind": "raw"}]},
    )
    assert archive.status_code == 200
    assert archive.content[:2] == b"PK"


def test_chat_answers_with_note(work_dir: Path, bili_json: Path, monkeypatch) -> None:
    captured: dict = {}

    def fake_chat(question, note_markdown, **kwargs):  # type: ignore[no-untyped-def]
        captured["question"] = question
        captured["note"] = note_markdown
        return "这是答案"

    monkeypatch.setattr(external_ai, "chat_with_config", fake_chat)
    client = _client(work_dir)
    assert client.post("/api/import", json={"path": str(bili_json)}).status_code == 200
    item = _ready_item(client)
    client.post(
        "/api/raw", json={"item_ids": [item["id"]], "style": "standard", "t1": False}
    )
    client.put(
        "/api/ai/settings",
        json={"base_url": "https://example.com/v1", "model": "m", "api_key": "k"},
    )
    response = client.post(
        "/api/chat",
        json={
            "item_id": item["id"],
            "kind": "raw",
            "messages": [{"role": "user", "content": "这段在讲什么？"}],
            "quote": "收藏不是仓库",
        },
    )
    assert response.status_code == 200
    assert response.json()["answer"] == "这是答案"
    assert captured["question"] == "这段在讲什么？"
    assert "收藏不是仓库" in captured["note"]


def test_ai_settings_roundtrip(work_dir: Path) -> None:
    client = _client(work_dir)
    initial = client.get("/api/ai/settings").json()
    assert initial["has_key"] is False

    saved = client.put(
        "/api/ai/settings",
        json={"base_url": "https://example.com/v1", "model": "test-model", "api_key": "sk-test"},
    ).json()
    assert saved["base_url"] == "https://example.com/v1"
    assert saved["has_key"] is True

    bad = client.put(
        "/api/ai/settings", json={"base_url": "example.com", "model": "x"}
    )
    assert bad.status_code == 400


class _FakeResponse:
    status_code = 200
    text = ""

    def __init__(self, content: str = "# 教学稿\n\n内容", finish: str | None = None) -> None:
        self._content = content
        self._finish = finish

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return {
            "choices": [
                {"message": {"content": self._content}, "finish_reason": self._finish}
            ]
        }


def test_prompt_switches_for_articles() -> None:
    video = external_ai._load_prompt(article=False)
    article = external_ai._load_prompt(article=True)
    assert "自测" in video and "逐步讲解" in video
    assert "论证链" in article and "可迁移" in article


def test_external_ai_expand(monkeypatch) -> None:
    monkeypatch.setattr(external_ai.httpx, "post", lambda *a, **k: _FakeResponse())
    markdown = external_ai.expand(
        "标题", "# 提纲", "原文段落", base_url="https://x/v1", model="m", key="k"
    )
    assert markdown.startswith("# 教学稿")


def test_external_ai_continues_when_truncated(monkeypatch) -> None:
    responses = [
        _FakeResponse("前半段", finish="length"),
        _FakeResponse("后半段", finish="stop"),
    ]
    calls = {"n": 0}

    def fake_post(*args: object, **kwargs: object) -> _FakeResponse:
        response = responses[min(calls["n"], len(responses) - 1)]
        calls["n"] += 1
        return response

    monkeypatch.setattr(external_ai.httpx, "post", fake_post)
    markdown = external_ai.expand(
        "标题", "# 提纲", "原文", base_url="https://x/v1", model="m", key="k"
    )
    assert "前半段" in markdown and "后半段" in markdown
    assert calls["n"] == 2
