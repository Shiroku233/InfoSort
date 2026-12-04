from __future__ import annotations

from pathlib import Path

import pytest

from infosort import asr, importers
from infosort.cli import main
from infosort.db import Db
from infosort.ingest import ingest


class FakeSegment:
    def __init__(self, start: float, end: float, text: str) -> None:
        self.start = start
        self.end = end
        self.text = text


class FakeModel:
    def transcribe(self, path: str, **kwargs: object):
        return iter([FakeSegment(0.0, 1.5, " 收藏不是仓库，是队列。 ")]), {"language": "zh"}


def test_transcribe_maps_to_segments(monkeypatch: pytest.MonkeyPatch, work_dir: Path) -> None:
    monkeypatch.setattr(asr, "available", lambda: True)
    monkeypatch.setattr(asr, "_load", lambda model_size, root: FakeModel())
    monkeypatch.setattr(asr, "_decode_audio", lambda path, sample_rate=16000: [0.0])
    audio = work_dir / "audio.wav"
    audio.write_bytes(b"RIFF")
    segments = asr.transcribe(audio)
    assert len(segments) == 1
    assert segments[0].start_ms == 0
    assert segments[0].end_ms == 1500
    assert segments[0].text == "收藏不是仓库，是队列。"


def test_transcribe_unavailable(monkeypatch: pytest.MonkeyPatch, work_dir: Path) -> None:
    monkeypatch.setattr(asr, "available", lambda: False)
    with pytest.raises(asr.AsrUnavailable):
        asr.transcribe(work_dir / "audio.wav")


def test_to_srt_format() -> None:
    text = asr.to_srt([asr.Segment(1000, 2500, "第一句"), asr.Segment(2500, 4000, "第二句")])
    assert "00:00:01,000 --> 00:00:02,500" in text
    assert "第一句" in text
    assert text.startswith("1\n")


def test_cli_asr_writes_item(
    data_root: Path, bili_json: Path, work_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = Db(data_root / "infosort.db")
    try:
        ingest(db, importers.load(bili_json), bili_json)
        item = next(row for row in db.list_items() if "收藏系统" in row["title"])
    finally:
        db.close()

    monkeypatch.setattr(
        asr, "transcribe", lambda media, **kwargs: [asr.Segment(0, 1200, "ASR 字幕内容。")]
    )
    code = main(
        ["--data-root", str(data_root), "asr", str(work_dir / "fake.wav"), "--item", item["id"]]
    )
    assert code == 0
    with Db(data_root / "infosort.db") as db:
        updated = db.get_item(item["id"])
        assert updated["status"] == "ready"
        text = db.get_text(item["id"])
        assert text["kind"] == "subtitle"
        assert text["text"] == "ASR 字幕内容。"
        assert len(db.get_segments(item["id"])) == 1
