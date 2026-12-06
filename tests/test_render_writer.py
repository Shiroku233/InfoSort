from __future__ import annotations

from pathlib import Path

from infosort import importers
from infosort.db import Db
from infosort.ingest import ingest
from infosort.render import render_item
from infosort.summarize import summarize
from infosort.writer import build_filename, write_markdown


def _prepare(data_root: Path, bili_json: Path):
    db = Db(data_root / "infosort.db")
    ingest(db, importers.load(bili_json), bili_json)
    item = db.list_items()[0]
    text_row = db.get_text(item["id"])
    return db, item, text_row["text"] if text_row else ""


def test_render_standard_contains_frontmatter_and_sections(
    data_root: Path, bili_json: Path
) -> None:
    db, item, text = _prepare(data_root, bili_json)
    try:
        summary = summarize(item["title"], text, None, "standard")
        md = render_item(item, summary, style="standard", tags=summary.keywords[:3])
        assert md.startswith("---")
        for key in (
            "infosort_id:",
            "source:",
            "source_url:",
            "summary_style: standard",
            "model: none",
        ):
            assert key in md
        assert "## 核心要点" in md
        assert "T0 抽取式" in md
        assert md.endswith("\n")
    finally:
        db.close()


def test_render_brief(data_root: Path, bili_json: Path) -> None:
    db, item, text = _prepare(data_root, bili_json)
    try:
        md = render_item(item, summarize(item["title"], text, None, "brief"), style="brief")
        assert "**适合**" in md
        assert "**局限**" in md
    finally:
        db.close()


def test_writer_never_overwrites(data_root: Path, bili_json: Path, work_dir: Path) -> None:
    db, item, text = _prepare(data_root, bili_json)
    try:
        summary = summarize(item["title"], text, None, "standard")
        md = render_item(item, summary, style="standard")
        out = work_dir / "out"
        first = write_markdown(out, item, md)
        second = write_markdown(out, item, md)
        third = write_markdown(out, item, md)
        assert first.exists() and second.exists() and third.exists()
        assert second.name.endswith(".new.md")
        assert third.name.endswith(".new-2.md")
        assert first.read_text(encoding="utf-8") == md
    finally:
        db.close()


def test_filename_rules(data_root: Path, bili_json: Path) -> None:
    db, item, _ = _prepare(data_root, bili_json)
    try:
        name = build_filename(item)
        assert name.endswith(".md")
        assert f"[{item['platform']}-" in name
        assert item["title"][:4] in name
    finally:
        db.close()


def test_bilibili_timestamps_are_clickable(data_root: Path, bili_json: Path) -> None:
    from infosort.subtitles import Segment

    db, item, _ = _prepare(data_root, bili_json)
    try:
        segments = [
            Segment(25_000, 30_000, "因此你需要把信息出口做成固定节奏。"),
            Segment(90_000, 95_000, "所以每周只处理 5 条高价值内容。"),
        ]
        summary = summarize(item["title"], " ".join(s.text for s in segments), segments)
        md = render_item(item, summary, style="standard")
        assert "?t=25" in md
        assert "[[00:25]](" in md
        assert "bilibili.com/video/BV1xx411c7mD" in md
    finally:
        db.close()


def test_t1_note_has_logic_chain(data_root: Path, bili_json: Path) -> None:
    from dataclasses import replace

    from infosort.summarize.t0 import Section

    db, item, text = _prepare(data_root, bili_json)
    try:
        summary = summarize(item["title"], text, None, "standard")
        summary = replace(
            summary,
            background="这条视频讲收藏系统的设计。",
            steps=[Section(label="收藏的本质", text="收藏不是仓库，是队列。", ts="[00:30]")],
            actions=["建立三个队列"],
            terms=[("queue", "队列")],
        )
        md = render_item(item, summary, style="standard", model="qwen2.5:3b")
        assert "## 逻辑链" in md
        assert "## 怎么用" in md
        assert "## 术语" in md
        assert "收藏不是仓库，是队列。" in md
        assert "model: qwen2.5:3b" in md
    finally:
        db.close()


def test_standard_output_respects_length_limit(data_root: Path, bili_json: Path) -> None:
    db, item, _ = _prepare(data_root, bili_json)
    try:
        long_text = "\n".join(
            f"第{i}点：因此你需要把信息出口做成固定节奏，避免收藏夹变成只进不出的河。"
            for i in range(40)
        )
        summary = summarize(item["title"], long_text, None, "standard")
        md = render_item(item, summary, style="standard")
        body = md.split("---\n", 2)[2] if md.startswith("---\n") else md
        assert len(body) <= 1200
        assert "## 核心要点" in body
    finally:
        db.close()
