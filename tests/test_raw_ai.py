"""RAW/processed 缓存、导出与通用外部 AI 接口。"""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from infosort import external_ai
from infosort.api import create_app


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

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return {"choices": [{"message": {"content": "# 教学稿\n\n内容"}}]}


def test_external_ai_expand(monkeypatch) -> None:
    monkeypatch.setattr(external_ai.httpx, "post", lambda *a, **k: _FakeResponse())
    markdown = external_ai.expand(
        "标题", "# 提纲", "原文段落", base_url="https://x/v1", model="m", key="k"
    )
    assert markdown.startswith("# 教学稿")
