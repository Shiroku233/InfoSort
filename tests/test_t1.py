from __future__ import annotations

from dataclasses import replace

import httpx
import pytest

from infosort import importers
from infosort.db import Db
from infosort.ingest import ingest
from infosort.service import execute_run
from infosort.summarize import t1
from infosort.summarize.t0 import Point, T0Result


class FakeResponse:
    def __init__(self, status_code: int = 200, payload: dict | None = None) -> None:
        self.status_code = status_code
        self._payload = payload or {}

    def json(self) -> dict:
        return self._payload

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            request = httpx.Request("POST", "http://127.0.0.1:11434/api/generate")
            response = httpx.Response(self.status_code, request=request)
            raise httpx.HTTPStatusError("bad status", request=request, response=response)


def _result() -> T0Result:
    return T0Result(
        one_liner="原标题结论",
        points=[Point("要点一", "[00:01]"), Point("要点二", "[00:02]")],
        limitations=["原局限"],
        keywords=["旧词"],
    )


def test_available_true(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(t1.httpx, "get", lambda *args, **kwargs: FakeResponse(200))
    assert t1.available() is True


def test_available_false_on_connection_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*args: object, **kwargs: object) -> FakeResponse:
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(t1.httpx, "get", boom)
    assert t1.available() is False


def test_rewrite_inherits_timestamps(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = {
        "response": (
            '{"one_liner": "改写结论", "points": [{"i": 0, "text": "改写一"},'
            ' {"i": 1, "text": "改写二"}], "limitations": ["改写局限"], "keywords": ["新词"]}'
        )
    }
    monkeypatch.setattr(t1.httpx, "post", lambda *args, **kwargs: FakeResponse(200, payload))
    original = _result()
    rewritten = t1.rewrite(original, "标题", "standard")
    assert rewritten.one_liner == "改写结论"
    assert [p.text for p in rewritten.points] == ["改写一", "改写二"]
    assert rewritten.points[0].ts == "[00:01]"
    assert rewritten.points[1].ts == "[00:02]"
    assert rewritten.limitations == ["改写局限"]
    assert rewritten.keywords == ["新词"]


def test_rewrite_rejects_invalid_json(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        t1.httpx, "post", lambda *args, **kwargs: FakeResponse(200, {"response": "不是 JSON"})
    )
    with pytest.raises(t1.T1Unavailable):
        t1.rewrite(_result(), "标题", "standard")


def test_rewrite_rejects_out_of_range_index(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = {"response": '{"one_liner": "x", "points": [{"i": 9, "text": "越界"}]}'}
    monkeypatch.setattr(t1.httpx, "post", lambda *args, **kwargs: FakeResponse(200, payload))
    with pytest.raises(t1.T1Unavailable):
        t1.rewrite(_result(), "标题", "standard")


def test_rewrite_raises_when_no_points() -> None:
    with pytest.raises(t1.T1Unavailable):
        t1.rewrite(T0Result(one_liner="x"), "标题", "standard")


def test_prompt_only_allows_existing_facts() -> None:
    prompt = t1.build_prompt(_result(), "标题", "standard")
    assert "不得添加原文没有的事实" in prompt
    assert "[0] 要点一" in prompt
    assert "只输出 JSON" in prompt


def test_service_falls_back_when_ollama_down(
    data_root, bili_json, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(t1, "available", lambda *args, **kwargs: False)
    db = Db(data_root / "infosort.db")
    try:
        ingest(db, importers.load(bili_json), bili_json)
        items = db.list_items()
        outcome = execute_run(
            db, items, style="standard", out_root=data_root / "out", t1=True, confirmed=True
        )
        assert outcome.t1_available is False
        assert outcome.t1_used == 0
        content = outcome.paths[0].read_text(encoding="utf-8")
        assert "model: none" in content
    finally:
        db.close()


def test_service_uses_t1_when_available(
    data_root, bili_json, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(t1, "available", lambda *args, **kwargs: True)

    def fake_rewrite(result: T0Result, title: str, style: str, **kwargs: object) -> T0Result:
        return replace(result, one_liner="T1 改写后的结论")

    monkeypatch.setattr(t1, "rewrite", fake_rewrite)
    db = Db(data_root / "infosort.db")
    try:
        ingest(db, importers.load(bili_json), bili_json)
        items = db.list_items()
        outcome = execute_run(
            db, items, style="standard", out_root=data_root / "out", t1=True, confirmed=True
        )
        assert outcome.t1_available is True
        assert outcome.t1_used == len(items)
        content = outcome.paths[0].read_text(encoding="utf-8")
        assert "T1 改写后的结论" in content
        assert "model: qwen2.5:3b" in content
    finally:
        db.close()
