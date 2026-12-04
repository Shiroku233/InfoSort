from __future__ import annotations

from infosort.subtitles import parse_srt, parse_vtt, segments_text


def test_parse_vtt_with_timestamps() -> None:
    text = (
        "WEBVTT\n\n"
        "00:00:01.000 --> 00:00:04.000\n收藏不是仓库，是队列。\n\n"
        "00:00:04.000 --> 00:00:08.000 align:start position:0%\n因此你需要的是一套淘汰规则。\n"
    )
    segments = parse_vtt(text)
    assert [s.text for s in segments] == ["收藏不是仓库，是队列。", "因此你需要的是一套淘汰规则。"]
    assert segments[0].start_ms == 1000
    assert segments[0].end_ms == 4000
    assert segments[1].start_ms == 4000


def test_parse_vtt_drops_duplicate_lines() -> None:
    text = (
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n同一句\n\n"
        "00:00:02.000 --> 00:00:03.000\n同一句\n"
    )
    assert len(parse_vtt(text)) == 1


def test_parse_srt() -> None:
    text = (
        "1\n00:00:01,000 --> 00:00:02,500\n第一句\n\n"
        "2\n00:00:02,500 --> 00:00:04,000\n第二句\n"
    )
    segments = parse_srt(text)
    assert len(segments) == 2
    assert segments[0].start_ms == 1000
    assert segments[1].end_ms == 4000
    assert segments_text(segments) == "第一句\n第二句"


def test_parse_vtt_skips_note_blocks() -> None:
    text = "WEBVTT\n\nNOTE 这是注释\n\n00:00:01.000 --> 00:00:02.000\n正文\n"
    assert [s.text for s in parse_vtt(text)] == ["正文"]
