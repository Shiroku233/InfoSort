"""media 的抽帧时间点：有字幕用字幕，无字幕按时长均匀取。"""

import pytest

from infosort.media import _ensure_duration, frame_count_for_duration, frame_timestamps


def test_duration_boundary() -> None:
    _ensure_duration(90 * 60)
    with pytest.raises(RuntimeError, match="超过 90 分钟"):
        _ensure_duration(90 * 60 + 1)


def test_frame_count_scales_with_duration() -> None:
    assert frame_count_for_duration(0) == 3
    assert frame_count_for_duration(10 * 60) == 4
    assert frame_count_for_duration(20 * 60) == 6
    assert frame_count_for_duration(45 * 60) == 8
    assert frame_count_for_duration(90 * 60) == 8


def test_frame_timestamps_without_segments() -> None:
    stamps = frame_timestamps([], 600, 4)
    assert len(stamps) == 4
    assert stamps == [75, 225, 375, 525]


def test_frame_timestamps_uses_segments() -> None:
    segments = [
        {"start_ms": 0, "end_ms": 10_000, "text": "开场"},
        {"start_ms": 300_000, "end_ms": 310_000, "text": "结尾"},
    ]
    stamps = frame_timestamps(segments, 600, 2)
    assert len(stamps) == 2
    assert all(0 <= stamp <= 600 for stamp in stamps)


def test_frame_timestamps_prefers_cue_sentences() -> None:
    segments = [
        {"start_ms": 100_000, "end_ms": 110_000, "text": "这一页展示了一个普通的配置界面"},
        {"start_ms": 120_000, "end_ms": 130_000, "text": "因此关键结论是：先备份再升级"},
        {"start_ms": 400_000, "end_ms": 410_000, "text": "最后总结一下三步操作"},
    ]
    stamps = frame_timestamps(segments, 600, 2)
    assert 120 in stamps
    assert len(stamps) == 2


def test_frame_timestamps_empty_duration() -> None:
    assert frame_timestamps([], 0, 4) == []
