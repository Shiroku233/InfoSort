"""运行服务：估算 → 拦截 → 生成 md → 记录消耗（CLI 与 API 共用）。"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path

from .config import Policy
from .db import Db
from .digest import DigestEntry, auto_theme, build_digest
from .ids import new_ulid
from .policy import Decision, Estimate, PolicyError, check, estimate
from .render import render_item
from .subtitles import Segment
from .summarize import summarize
from .timeutil import date_stamp, to_iso_z, utc_now
from .writer import write_markdown


@dataclass
class RunOutcome:
    run_id: str
    paths: list[Path] = field(default_factory=list)
    elapsed_ms: int = 0
    estimate: Estimate | None = None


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

    selection = selection or {
        "mode": "items",
        "item_ids": [item["id"] for item in items],
        "description": f"{len(items)} 条手动勾选",
    }
    started = time.perf_counter()
    run_id = db.start_run(selection, policy.as_dict())
    written: list[Path] = []
    try:
        if style == "digest":
            written.append(
                _write_digest(db, items, style=style, out_root=Path(out_root),
                              theme=theme, run_id=run_id)
            )
        else:
            texts = load_texts(db, items)
            for item in items:
                written.append(
                    _write_single(db, item, texts[item["id"]], style=style,
                                  out_root=Path(out_root), run_id=run_id)
                )
    except Exception as exc:
        db.finish_run(run_id, "failed", str(exc))
        raise
    elapsed_ms = int((time.perf_counter() - started) * 1000)
    db.add_consumption(
        run_id=run_id,
        items=len(items),
        total_duration_sec=est.total_duration_sec,
        chunks=est.chunks,
        llm_calls=est.llm_calls,
        elapsed_ms=elapsed_ms,
    )
    db.finish_run(run_id, "ok")
    return RunOutcome(run_id=run_id, paths=written, elapsed_ms=elapsed_ms, estimate=est)


def _write_single(
    db: Db,
    item,
    text: str,
    *,
    style: str,
    out_root: Path,
    run_id: str,
) -> Path:
    summary = summarize(item["title"], text, load_segments(db, item["id"]), style)
    md = render_item(item, summary, style=style, tags=summary.keywords[:3] or None)
    path = write_markdown(out_root, item, md)
    db.add_summary(item_id=item["id"], run_id=run_id, style=style, content_md=md)
    db.set_item_status(item["id"], "summarized")
    return path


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
        DigestEntry(item, summarize(item["title"], _text_of(db, item["id"]), load_segments(db, item["id"])))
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


def common_platform(items: list) -> str:
    platforms = {item["platform"] for item in items}
    return platforms.pop() if len(platforms) == 1 else ""
