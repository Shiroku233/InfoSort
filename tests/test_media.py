"""media 的抽帧时间点：有字幕用字幕，无字幕按时长均匀取。"""

import pytest

from infosort.media import _ensure_duration, frame_timestamps


def test_duration_boundary() -> None:
    _ensure_duration(90 * 60)
    with pytest.raises(RuntimeError, match="超过 90 分钟"):
        _ensure_duration(90 * 60 + 1)


def test_frame_timestamps_without_segments() -> None:
    stamps = frame_timestamps([], 600, 4)
    assert len(stamps) == 4
    assert stamps == [75, 225, 375, 525]


def test_frame_timestamps_uses_segments() -> None:
    segments = [
        {"start_ms": 0, "end_ms": 10_000},
        {"start_ms": 300_000, "end_ms": 310_000},
    ]
    stamps = frame_timestamps(segments, 600, 2)
    assert len(stamps) == 2
    assert all(0 <= stamp <= 600 for stamp in stamps)


def test_frame_timestamps_empty_duration() -> None:
    assert frame_timestamps([], 0, 4) == []
