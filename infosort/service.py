"""运行服务：估算 → 拦截 → 生成 md → 记录消耗（CLI 与 API 共用）。"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path

from .config import Policy, t1_model
from .db import Db
from .digest import DigestEntry, auto_theme, build_digest
from .ids import new_ulid
from .log import get_logger, safe
from .policy import Decision, Estimate, PolicyError, check, estimate
from .render import render_item
from .subtitles import Segment
from .summarize import summarize
from .summarize import t1 as t1_service
from .text import split_sentences
from .timeutil import date_stamp, to_iso_z, utc_now
from .writer import write_markdown

logger = get_logger()


@dataclass
class RunOutcome:
    run_id: str
    paths: list[Path] = field(default_factory=list)
    elapsed_ms: int = 0
    estimate: Estimate | None = None
    t1_available: bool = False
    t1_used: int = 0
    t1_fallback: int = 0


def load_texts(db: Db, items: list) -> dict[str, str]:
    texts: dict[str, str] = {}
    for item in items:
        row = db.get_text(item["id"])
        texts[item["id"]] = row["text"] if row else ""
    return texts


def load_segments(db: Db, item_id: str) -> list[Segment]:
    return [
        Segment(start_ms=row["start_ms"] or 0, end_ms=row["end_ms"] or 0, text=row["text"])
        for row in db.get_segments(item_id)
    ]


def records_for(db: Db, items: list) -> list[dict]:
    texts = load_texts(db, items)
    return [
        {
            "id": item["id"],
            "title": item["title"],
            "duration_sec": item["duration_sec"],
            "chars": len(texts[item["id"]]),
        }
        for item in items
    ]


def plan(
    db: Db,
    items: list,
    policy: Policy,
    *,
    style: str,
    t1_enabled: bool = False,
    confirm: bool = False,
) -> tuple[Estimate, Decision]:
    records = records_for(db, items)
    est = estimate(records, policy, style, t1_enabled)
    decision = check(
        records,
        policy,
        style=style,
        t1_enabled=t1_enabled,
        runs_today=db.runs_today(),
        confirm=confirm,
    )
    return est, decision


def execute_run(
    db: Db,
    items: list,
    *,
    style: str,
    out_root: str | Path,
    theme: str | None = None,
    t1: bool = False,
    policy: Policy | None = None,
    confirmed: bool = False,
    selection: dict | None = None,
) -> RunOutcome:
    policy = policy or Policy()
    records = records_for(db, items)
    est = estimate(records, policy, style, t1)
    decision = check(
        records,
        policy,
        style=style,
        t1_enabled=t1,
        runs_today=db.runs_today(),
        confirm=confirmed,
    )
    if not decision.ok:
        raise PolicyError("；".join(decision.errors))
    logger.info("run.start style=%s items=%d t1=%s", style, len(items), t1)

    selection = selection or {
        "mode": "items",
        "item_ids": [item["id"] for item in items],
        "description": f"{len(items)} 条手动勾选",
    }
    started = time.perf_counter()
    run_id = db.start_run(selection, policy.as_dict())
    written: list[Path] = []
    use_t1 = bool(t1) and style != "digest"
    t1_available = t1_service.available() if use_t1 else False
    stats = {"t1_used": 0, "t1_fallback": 0, "llm_calls": 0}
    try:
        if style == "digest":
            written.append(
                _write_digest(
                    db, items, style=style, out_root=Path(out_root), theme=theme, run_id=run_id
                )
            )
        else:
            texts = load_texts(db, items)
            for item in items:
                written.append(
                    _write_single(
                        db,
                        item,
                        texts[item["id"]],
                        style=style,
                        out_root=Path(out_root),
                        run_id=run_id,
                        t1_available=t1_available,
                        stats=stats,
                        max_calls=policy.max_llm_calls_per_item,
                    )
                )
    except Exception as exc:
        logger.warning("run.failed run_id=%s error=%s", run_id, safe(str(exc)))
        db.finish_run(run_id, "failed", str(exc))
        raise
    elapsed_ms = int((time.perf_counter() - started) * 1000)
    db.add_consumption(
        run_id=run_id,
        items=len(items),
        total_duration_sec=est.total_duration_sec,
        chunks=est.chunks,
        llm_calls=stats["llm_calls"],
        elapsed_ms=elapsed_ms,
    )
    db.finish_run(run_id, "ok")
    logger.info(
        "run.ok run_id=%s files=%d elapsed_ms=%d t1_used=%d t1_fallback=%d",
        run_id,
        len(written),
        elapsed_ms,
        stats["t1_used"],
        stats["t1_fallback"],
    )
    return RunOutcome(
        run_id=run_id,
        paths=written,
        elapsed_ms=elapsed_ms,
        estimate=est,
        t1_available=t1_available,
        t1_used=stats["t1_used"],
        t1_fallback=stats["t1_fallback"],
    )


def _write_single(
    db: Db,
    item,
    text: str,
    *,
    style: str,
    out_root: Path,
    run_id: str,
    t1_available: bool,
    stats: dict,
    max_calls: int = 4,
) -> Path:
    segments = load_segments(db, item["id"])
    summary = summarize(item["title"], text, segments, style)
    model = "none"
    if t1_available and text.strip():
        try:
            outcome = t1_service.analyze(item["title"], text, segments, style, max_calls=max_calls)
            summary = outcome.result
            model = t1_model()
            stats["t1_used"] += 1
            stats["llm_calls"] += outcome.calls
        except t1_service.T1Unavailable:
            stats["t1_fallback"] += 1
    md = render_item(
        item,
        summary,
        style=style,
        model=model,
        tags=summary.keywords[:3] or None,
        transcript_lines=_transcript_paragraphs(segments, text),
        frames=_frame_links(out_root, item["id"]),
    )
    path = write_markdown(out_root, item, md)
    db.add_summary(item_id=item["id"], run_id=run_id, style=style, content_md=md, model=model)
    db.set_item_status(item["id"], "summarized")
    return path


def _transcript_paragraphs(segments: list[Segment], text: str, max_chars: int = 420) -> list[dict]:
    """把 ASR 字幕整理成段落（不标时间戳），并保留时间范围供插图定位。"""
    paragraphs: list[dict] = []
    buffer: list[str] = []
    length = 0
    start_ms: int | None = None
    end_ms: int | None = None
    previous_end = 0

    def flush() -> None:
        nonlocal buffer, length, start_ms, end_ms
        if buffer:
            paragraphs.append({"text": "".join(buffer), "start_ms": start_ms, "end_ms": end_ms})
            buffer = []
            length = 0
            start_ms = None
            end_ms = None

    if segments:
        for segment in segments:
            content = " ".join(segment.text.split())
            if not content:
                continue
            gap = segment.start_ms - previous_end
            if buffer and (length + len(content) > max_chars or gap > 45_000):
                flush()
            if start_ms is None:
                start_ms = segment.start_ms
            end_ms = segment.end_ms or segment.start_ms
            buffer.append(content)
            length += len(content)
            previous_end = end_ms
    else:
        for sentence in split_sentences(text):
            if buffer and length + len(sentence) > max_chars:
                flush()
            buffer.append(sentence)
            length += len(sentence)
    flush()
    return paragraphs


def _frame_links(out_root: Path, item_id: str) -> list[dict]:
    """如果 scripts/fetch_frames.py 生成过关键帧，就附到笔记里。"""
    from .ids import short_id

    sid = short_id(item_id)
    asset_dir = Path(out_root) / "assets" / sid
    if not asset_dir.is_dir():
        return []
    frames: list[dict] = []
    for path in sorted(asset_dir.glob("shot-*.*")):
        try:
            seconds = int(path.stem.split("-")[1])
        except (IndexError, ValueError):
            seconds = 0
        label = f"{seconds // 60:02d}:{seconds % 60:02d}"
        frames.append(
            {
                "path": f"../assets/{sid}/{path.name}",
                "caption": f"{label} 画面",
                "ms": seconds * 1000,
            }
        )
    return frames


def _write_digest(
    db: Db,
    items: list,
    *,
    style: str,
    out_root: Path,
    theme: str | None,
    run_id: str,
) -> Path:
    entries = [
        DigestEntry(
            item, summarize(item["title"], _text_of(db, item["id"]), load_segments(db, item["id"]))
        )
        for item in items
    ]
    theme = theme or auto_theme(platform=common_platform(items))
    digest_id = new_ulid()
    created = to_iso_z(utc_now())
    md = build_digest(entries, theme=theme, style=style, digest_id=digest_id, created_at=created)
    fake_row = {
        "id": digest_id,
        "title": theme,
        "platform": common_platform(items) or "mixed",
        "published_at": None,
        "imported_at": created,
    }
    path = write_markdown(out_root, fake_row, md, day=date_stamp(created))
    db.add_summary(item_id=None, run_id=run_id, style="digest", content_md=md)
    return path


def _text_of(db: Db, item_id: str) -> str:
    row = db.get_text(item_id)
    return row["text"] if row else ""


# -- RAW / processed 缓存与导出 -------------------------------------------
def build_raw(
    db: Db,
    item,
    *,
    style: str = "standard",
    t1: bool = True,
    include_frames: bool = False,
    out_root: Path | None = None,
    max_calls: int = 4,
) -> dict:
    """本地生成 RAW（不写文件，存 notes 缓存）；可选抽画面。"""
    item_id = item["id"]
    text = _text_of(db, item_id)
    if not text.strip():
        raise ValueError("条目没有文本：先补字幕")
    segments = load_segments(db, item_id)
    root = Path(out_root) if out_root else db.path.parent
    if include_frames:
        from . import media

        media.extract_frames(root, item_id, 4)
    summary = summarize(item["title"], text, segments, style)
    model = "none"
    calls = 0
    fallback = False
    if t1:
        try:
            outcome = t1_service.analyze(item["title"], text, segments, style, max_calls=max_calls)
            summary = outcome.result
            model = t1_model()
            calls = outcome.calls
        except t1_service.T1Unavailable:
            fallback = True
    md = render_item(
        item,
        summary,
        style=style,
        model=model,
        tags=summary.keywords[:3] or None,
        transcript_lines=_transcript_paragraphs(segments, text),
        frames=_frame_links(root, item_id),
    )
    meta = {
        "style": style,
        "model": model,
        "engine": "T1" if model != "none" else "T0",
        "t1_fallback": fallback,
        "llm_calls": calls,
        "frames": len(_frame_links(root, item_id)),
        "created_at": to_iso_z(utc_now()),
    }
    db.save_note(item_id, "raw", md, meta)
    return {"item_id": item_id, "markdown": md, "meta": meta}


def process_note(
    db: Db,
    item_id: str,
    *,
    include_transcript: bool = True,
    timeout: float = 180.0,
) -> dict:
    """把 RAW + 原文发给用户配置的外部 AI，产出 processed（缓存）。"""
    from . import external_ai

    item = db.get_item(item_id)
    if item is None:
        raise ValueError("条目不存在")
    raw = db.get_note(item_id, "raw")
    if raw is None:
        raise ValueError("还没有 RAW：先生成本地提纲")
    transcript = ""
    if include_transcript:
        text = _text_of(db, item_id)
        transcript = "\n\n".join(
            paragraph["text"]
            for paragraph in _transcript_paragraphs(load_segments(db, item_id), text)
        )
    cfg = external_ai.config(db)
    markdown = external_ai.expand(
        item["title"],
        raw["content"],
        transcript,
        base_url=cfg["base_url"],
        model=cfg["model"],
        key=external_ai.api_key(db),
        platform=item["platform"] or "",
        kind=item["kind"] or "",
        timeout=timeout,
        max_tokens=cfg["max_tokens"],
    )
    meta = {
        "model": cfg["model"],
        "base_url": cfg["base_url"],
        "include_transcript": include_transcript,
        "created_at": to_iso_z(utc_now()),
    }
    db.save_note(item_id, "processed", markdown, meta)
    return {"item_id": item_id, "markdown": markdown, "meta": meta}


def export_note(db: Db, item_id: str, kind: str, out_root: Path) -> Path:
    """把缓存的 RAW/processed 导出成 md 文件（不覆盖同名）。"""
    item = db.get_item(item_id)
    if item is None:
        raise ValueError("条目不存在")
    note = db.get_note(item_id, kind)
    if note is None:
        raise ValueError(f"还没有 {kind} 笔记")
    path = write_markdown(out_root, item, note["content"])
    db.set_item_status(item_id, "summarized")
    return path


def common_platform(items: list) -> str:
    platforms = {item["platform"] for item in items}
    return platforms.pop() if len(platforms) == 1 else ""
