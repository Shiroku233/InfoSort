from __future__ import annotations

from dataclasses import replace

import httpx
import pytest

from infosort import importers
from infosort.db import Db
from infosort.ingest import ingest
from infosort.service import execute_run
from infosort.subtitles import Segment
from infosort.summarize import t1
from infosort.summarize.t0 import summarize as t0_summarize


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


def _map_payload(summary: str, points: list[tuple[str, str]]) -> dict:
    import json

    return {
        "response": json.dumps(
            {"summary": summary, "points": [{"text": t, "t": ts} for t, ts in points]},
            ensure_ascii=False,
        )
    }


def test_available_true(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(t1.httpx, "get", lambda *args, **kwargs: FakeResponse(200))
    assert t1.available() is True


def test_available_false_on_connection_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*args: object, **kwargs: object) -> FakeResponse:
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(t1.httpx, "get", boom)
    assert t1.available() is False


def test_analyze_single_chunk(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = _map_payload("这一段讲收藏要变成队列。", [("收藏是队列，不是仓库", "00:12")])
    monkeypatch.setattr(t1.httpx, "post", lambda *args, **kwargs: FakeResponse(200, payload))
    text = "收藏是队列，不是仓库。"
    outcome = t1.analyze("标题", text, None, "standard")
    assert outcome.calls == 2  # 1 次 map + 1 次 reduce（reduce 失败回退 map）
    assert outcome.result.points[0].text.startswith("收藏是队列")
    assert outcome.result.points[0].ts == "[00:12]"
    assert outcome.result.points[0].ts_ms == 12_000
    assert outcome.result.sections
    assert outcome.result.one_liner == "这一段讲收藏要变成队列。"


def test_analyze_chunks_and_reduce(monkeypatch: pytest.MonkeyPatch) -> None:
    import json

    calls: list[int] = []
    reduce_payload = {
        "response": json.dumps(
            {
                "thesis": "收藏要变成队列，并且每周只处理五条。",
                "background": "这条视频回答怎么让收藏真正被消化。",
                "topics": [
                    {
                        "title": "收藏的本质",
                        "intro": "先说清楚收藏不是仓库。",
                        "points": [{"text": "收藏不是仓库，而是待处理队列。", "t": "00:30"}],
                    },
                    {
                        "title": "处理节奏",
                        "points": [{"text": "每周只从稍后看里取五条处理。", "t": "02:00"}],
                    },
                ],
                "caveats": ["依赖自我判断"],
                "terms": [{"term": "queue", "meaning": "队列"}],
            },
            ensure_ascii=False,
        )
    }

    def fake_post(*args: object, **kwargs: object) -> FakeResponse:
        calls.append(1)
        if len(calls) == 1:
            return FakeResponse(200, _map_payload("第一段讲队列。", [("收藏是队列", "00:30")]))
        if len(calls) == 2:
            return FakeResponse(
                200, _map_payload("第二段讲处理节奏。", [("每周只处理五条", "02:00")])
            )
        return FakeResponse(200, reduce_payload)

    monkeypatch.setattr(t1.httpx, "post", fake_post)
    segments = [
        Segment(0, 1000, "因此第一条要点是把收藏变成队列。" * 100),
        Segment(60_000, 61_000, "因此第二条要点是每周只处理五条。" * 100),
    ]
    outcome = t1.analyze(
        "标题", " ".join(s.text for s in segments), segments, "standard", max_calls=3
    )
    assert outcome.calls == 3
    titles = [topic.title for topic in outcome.result.topics]
    assert "收藏的本质" in titles and "处理节奏" in titles
    first = next(topic for topic in outcome.result.topics if topic.title == "收藏的本质")
    second = next(topic for topic in outcome.result.topics if topic.title == "处理节奏")
    assert first.intro == "先说清楚收藏不是仓库。"
    assert outcome.result.terms == [("queue", "队列")]
    assert next(point.ts for point in first.points) == "[00:30]"
    assert next(point.ts for point in second.points) == "[02:00]"
    assert outcome.result.one_liner.startswith("收藏要变成队列")


def test_analyze_reduce_failure_falls_back_to_map(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[int] = []

    def fake_post(*args: object, **kwargs: object) -> FakeResponse:
        calls.append(1)
        if len(calls) == 1:
            return FakeResponse(200, _map_payload("第一段概括。", [("第一条要点", "00:10")]))
        return FakeResponse(200, {"response": "不是 JSON"})

    monkeypatch.setattr(t1.httpx, "post", fake_post)
    outcome = t1.analyze("标题", "因此这是一段足够长的字幕文本。", None, "standard")
    assert outcome.calls == 2
    assert outcome.result.points[0].text == "第一条要点"
    assert outcome.result.sections


def test_analyze_rejects_invalid_json(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        t1.httpx, "post", lambda *args, **kwargs: FakeResponse(200, {"response": "不是 JSON"})
    )
    with pytest.raises(t1.T1Unavailable):
        t1.analyze("标题", "因此这是一段有效的字幕文本。", None, "standard")


def test_analyze_rejects_empty_text() -> None:
    with pytest.raises(t1.T1Unavailable):
        t1.analyze("标题", "   ", None, "standard")


def test_analyze_raises_when_no_points(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        t1.httpx,
        "post",
        lambda *args, **kwargs: FakeResponse(
            200, {"response": '{"summary":"只有概括","points":[]}'}
        ),
    )
    with pytest.raises(t1.T1Unavailable):
        t1.analyze("标题", "因此这是一段有效的字幕文本。", None, "standard")


def test_prompt_rules() -> None:
    prompt = t1.build_map_prompt("标题", ["[01:00] 因此要控制数量"], 1, 2)
    assert "不得编造" in prompt
    assert "时间戳只能从下面原文里选" in prompt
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
        assert "model: none" in outcome.paths[0].read_text(encoding="utf-8")
    finally:
        db.close()


def test_service_uses_t1_and_records_calls(
    data_root, bili_json, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(t1, "available", lambda *args, **kwargs: True)

    def fake_analyze(
        title: str, text: str, segments, style: str, **kwargs: object
    ) -> t1.AnalyzeOutcome:
        base = t0_summarize(title, text, segments, style)
        return t1.AnalyzeOutcome(replace(base, one_liner="T1 提炼后的结论"), calls=2)

    monkeypatch.setattr(t1, "analyze", fake_analyze)
    db = Db(data_root / "infosort.db")
    try:
        ingest(db, importers.load(bili_json), bili_json)
        items = db.list_items()
        outcome = execute_run(
            db, items, style="standard", out_root=data_root / "out", t1=True, confirmed=True
        )
        assert outcome.t1_available is True
        assert outcome.t1_used == 1  # 只有一条有正文
        contents = [path.read_text(encoding="utf-8") for path in outcome.paths]
        assert any("T1 提炼后的结论" in content for content in contents)
        assert any(f"model: {t1.t1_model()}" in content for content in contents)
        row = db.conn.execute(
            "SELECT llm_calls FROM consumption_log ORDER BY id DESC LIMIT 1"
        ).fetchone()
        assert row["llm_calls"] == 2
    finally:
        db.close()
