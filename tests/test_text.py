from __future__ import annotations

from infosort.ids import new_ulid, short_id, source_ref
from infosort.text import (
    chunk_text,
    detect_platform,
    human_duration,
    normalize_url,
    parse_duration,
    sanitize_filename,
    truncate,
)


def test_ulid_and_short_id() -> None:
    uid = new_ulid()
    assert len(uid) == 26
    assert short_id(uid) == uid[-8:].lower()
    assert source_ref("bilibili", "video", "BV1xx") == "bilibili:video:BV1xx"


def test_normalize_url_strips_tracking() -> None:
    url = "https://www.bilibili.com/video/BV1xx411c7mD/?spm_id_from=333&vd_source=abc&utm_source=x&p=1#reply"
    assert normalize_url(url) == "https://www.bilibili.com/video/BV1xx411c7mD?p=1"
    assert normalize_url("ftp://example.com/a") == ""
    assert normalize_url("") == ""


def test_detect_platform() -> None:
    assert detect_platform("https://www.bilibili.com/video/BV1") == "bilibili"
    assert detect_platform("https://b23.tv/abc") == "bilibili"
    assert detect_platform("https://zhuanlan.zhihu.com/p/1") == "zhihu"
    assert detect_platform("https://www.xiaohongshu.com/explore/1") == "xhs"
    assert detect_platform("https://example.com/a") == "web"
    assert detect_platform("", "知乎") == "zhihu"


def test_parse_duration() -> None:
    assert parse_duration(1234) == 1234
    assert parse_duration("20:34") == 1234
    assert parse_duration("1:02:03") == 3723
    assert parse_duration("1h2m3s") == 3723
    assert parse_duration("12分34秒") == 754
    assert parse_duration(None) is None
    assert parse_duration("abc") is None


def test_human_duration() -> None:
    assert human_duration(1234) == "20:34"
    assert human_duration(3723) == "1:02:03"
    assert human_duration(None) == "未知"


def test_sanitize_filename() -> None:
    assert sanitize_filename('a/b\\c:d*e?f"g<h>i|j') == "a b c d e f g h i j"
    assert sanitize_filename("   ") == "untitled"
    assert len(sanitize_filename("长" * 200)) == 80


def test_chunk_text_respects_limit() -> None:
    text = "\n\n".join("段落" + str(i) * 10 for i in range(100))
    chunks = chunk_text(text, size=200)
    assert len(chunks) > 1
    assert all(len(c) <= 200 for c in chunks)


def test_truncate() -> None:
    assert truncate("abcdef", 3) == "ab…"
    assert truncate("abc", 10) == "abc"
