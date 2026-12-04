from __future__ import annotations

from infosort.subtitles import Segment
from infosort.summarize import summarize

_TEXT = (
    "收藏系统的核心不是存得更多，而是让每条内容有明确的下一步。\n"
    "收藏动作只要 0.5 秒，消费却要 10 到 60 分钟。\n"
    "因此你需要的是一套淘汰规则，而不是更大的收藏夹。\n"
    "作者建议每周只处理 5 条高价值内容。\n"
    "但是这依赖个人判断，没有对照实验。\n"
)


def test_points_have_timestamps() -> None:
    segments = [
        Segment(1000, 4000, "收藏系统的核心不是存得更多，而是让每条内容有明确的下一步。"),
        Segment(4000, 9000, "因此你需要的是一套淘汰规则，而不是更大的收藏夹。"),
        Segment(9000, 14000, "作者建议每周只处理 5 条高价值内容。"),
    ]
    result = summarize("如何设计收藏系统", " ".join(s.text for s in segments), segments)
    assert result.points
    assert any(point.ts for point in result.points)
    assert result.one_liner
    assert not result.info_insufficient
    assert result.limitations


def test_empty_content_marks_insufficient() -> None:
    result = summarize("只有标题", "", None)
    assert result.info_insufficient
    assert "信息不足" in result.one_liner
    assert result.points == []


def test_brief_respects_point_limit() -> None:
    text = "\n".join(f"第{i}点：因此你需要关注信息出口，而不是入口。" for i in range(12))
    result = summarize("多要点", text, None, style="brief")
    assert len(result.points) <= 5
    assert all(len(point.text) <= 45 for point in result.points)


def test_standard_has_sections_and_quote() -> None:
    result = summarize("标题", _TEXT, None, style="standard")
    assert result.sections
    assert result.quote is not None
    assert result.quote.text in _TEXT
    assert len(result.points) <= 7


def test_default_limitation_when_none_in_text() -> None:
    result = summarize("标题", "今天天气很好。\n我们去公园散步。\n", None)
    assert result.limitations
    assert "原文没有明确写局限" in result.limitations[0]
