"""命令行：导入 → 库/搜索 → 限制估算 → T0 摘要 → 写 md（MVP 的可用壳）。

用法：
    uv run python -m infosort import fixtures/samples/bilishelf.json
    uv run python -m infosort list
    uv run python -m infosort summarize --ids <id> --style standard
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from . import __version__, importers
from .config import Policy, data_root, db_path, output_dir
from .db import Db
from .digest import DigestEntry, auto_theme, build_digest
from .ids import new_ulid, short_id
from .ingest import ingest
from .policy import check, estimate
from .render import render_item
from .subtitles import Segment
from .summarize import summarize
from .text import human_duration, truncate
from .timeutil import date_stamp, to_iso_z, utc_now
from .writer import write_markdown


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        parser.print_help()
        return 1
    handler = {
        "import": _cmd_import,
        "list": _cmd_list,
        "search": _cmd_search,
        "show": _cmd_show,
        "summarize": _cmd_summarize,
        "stats": _cmd_stats,
    }[args.command]
    try:
        return handler(args)
    except KeyboardInterrupt:
        print("\n已取消；已完成的结果保留。")
        return 130


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="infosort", description="把收藏变成可编辑的 Markdown 摘要")
    parser.add_argument("--version", action="version", version=f"infosort {__version__}")
    parser.add_argument("--data-root", help="数据目录（默认 %LOCALAPPDATA%/InfoSort）")
    parser.add_argument("--db", help="直接指定 infosort.db 路径")
    sub = parser.add_subparsers(dest="command")

    p_import = sub.add_parser("import", help="导入导出文件/文件夹")
    p_import.add_argument("path", help="JSON/CSV/MD 文件，或 yt-dlp 导出文件夹")
    p_import.add_argument("--preview", type=int, default=10, help="预览前 N 条")

    p_list = sub.add_parser("list", help="列出条目")
    p_list.add_argument("--limit", type=int, default=30)
    p_list.add_argument("--platform")
    p_list.add_argument("--status")
    p_list.add_argument("--collection")
    p_list.add_argument("--query")
    p_list.add_argument("--json", action="store_true", help="输出 JSON（便于脚本/测试）")

    p_search = sub.add_parser("search", help="FTS5 搜索（支持中文）")
    p_search.add_argument("query")
    p_search.add_argument("--limit", type=int, default=20)

    p_show = sub.add_parser("show", help="查看一条（可用短 id 后缀）")
    p_show.add_argument("id")

    p_sum = sub.add_parser("summarize", help="生成摘要并写 md")
    p_sum.add_argument("--ids", nargs="+", help="条目 id（可多个/短后缀）")
    p_sum.add_argument("--collection", help="按收藏夹名选择")
    p_sum.add_argument("--query", help="按搜索结果选择")
    p_sum.add_argument("--style", choices=["brief", "standard", "digest"], default="standard")
    p_sum.add_argument("--theme", help="digest 标题（默认按收藏夹/筛选自动生成）")
    p_sum.add_argument("--out", help="输出目录（默认 数据目录/output）")
    p_sum.add_argument("--t1", action="store_true", help="启用 T1（暂未接入，仅计数/降级）")
    p_sum.add_argument("--yes", action="store_true", help="超限二次确认")
    p_sum.add_argument("--dry-run", action="store_true", help="只估算，不执行")
    p_sum.add_argument("--limit", type=int, default=100, help="选择上限（仍受 20 条策略限制）")

    sub.add_parser("stats", help="库统计")
    return parser


# -- 命令 ------------------------------------------------------------------
def _cmd_import(args: argparse.Namespace) -> int:
    result = importers.load(Path(args.path))
    with _open_db(args) as db:
        stats = ingest(db, result, args.path)
    print(f"导入完成：{stats.total} 条，新增 {stats.created}，重复跳过 {stats.skipped}")
    print(f"待补文本(needs_text) {stats.needs_text} · 待核对(needs_review) {stats.needs_review}")
    for warning in stats.warnings:
        print(f"  ! {warning}")
    if stats.created:
        with _open_db(args) as db:
            rows = db.list_items(limit=args.preview)
        _print_items(rows)
    return 0


def _cmd_list(args: argparse.Namespace) -> int:
    with _open_db(args) as db:
        rows = db.list_items(
            platform=args.platform,
            status=args.status,
            collection_name=args.collection,
            query=args.query,
            limit=args.limit,
        )
    if args.json:
        print(json.dumps([dict(row) for row in rows], ensure_ascii=False, indent=2))
        return 0
    _print_items(rows)
    return 0


def _cmd_search(args: argparse.Namespace) -> int:
    with _open_db(args) as db:
        rows = db.list_items(query=args.query, limit=args.limit)
    _print_items(rows)
    return 0


def _cmd_show(args: argparse.Namespace) -> int:
    with _open_db(args) as db:
        item = _resolve(db, args.id)
        if item is None:
            print(f"找不到条目：{args.id}")
            return 1
        text = db.get_text(item["id"])
        print(f"{item['title']}\n  id: {item['id']}  platform: {item['platform']}  status: {item['status']}")
        print(f"  url: {item['url']}\n  author: {item['author'] or '-'}  duration: {human_duration(item['duration_sec'])}")
        if item["missing_fields"]:
            print(f"  missing: {item['missing_fields']}")
        preview = (text["text"] if text else "")[:300]
        print(f"  text({text['char_count'] if text else 0} chars): {truncate(preview, 300)}")
    return 0


def _cmd_stats(args: argparse.Namespace) -> int:
    with _open_db(args) as db:
        total = db.conn.execute("SELECT COUNT(*) n FROM items").fetchone()["n"]
        by_status = db.conn.execute(
            "SELECT status, COUNT(*) n FROM items GROUP BY status ORDER BY n DESC"
        ).fetchall()
        by_platform = db.conn.execute(
            "SELECT platform, COUNT(*) n FROM items GROUP BY platform ORDER BY n DESC"
        ).fetchall()
    print(f"条目总数：{total}")
    print("按状态：" + "，".join(f"{r['status']}={r['n']}" for r in by_status))
    print("按平台：" + "，".join(f"{r['platform']}={r['n']}" for r in by_platform))
    return 0


def _cmd_summarize(args: argparse.Namespace) -> int:
    policy = Policy()
    with _open_db(args) as db:
        items = _select(db, args)
        if not items:
            print("没有匹配的条目；先用 import/list 看看。")
            return 1
        texts = _load_texts(db, items)
        records = [
            {
                "id": item["id"],
                "title": item["title"],
                "duration_sec": item["duration_sec"],
                "chars": len(texts[item["id"]]),
            }
            for item in items
        ]
        est = estimate(records, policy, args.style, args.t1)
        duration_text = human_duration(est.total_duration_sec) if est.total_duration_sec else "未知"
        print(
            f"选中 {est.count} 条 · 总时长 {duration_text}"
            f" · 分块 {est.chunks} · 预计 {est.est_seconds}s · 输出 {est.output_files} 个文件"
        )
        for warning in est.warnings:
            print(f"  ! {warning}")
        decision = check(
            records,
            policy,
            style=args.style,
            t1_enabled=args.t1,
            runs_today=db.runs_today(),
            confirm=args.yes,
        )
        for warning in decision.warnings:
            print(f"  ! {warning}")
        for error in decision.errors:
            print(f"  x {error}")
        if args.dry_run:
            return 0 if decision.ok else 2
        if not decision.ok:
            return 2

        out_root = Path(args.out) if args.out else output_dir(
            Path(args.data_root) if args.data_root else data_root()
        )
        selection = {
            "mode": "items" if args.ids else "collection" if args.collection else "filter",
            "item_ids": [item["id"] for item in items],
            "description": args.collection or args.query or f"{len(items)} 条手动勾选",
        }
        started = time.perf_counter()
        run_id = db.start_run(selection, policy.as_dict())
        written: list[Path] = []
        try:
            if args.style == "digest":
                written.append(_write_digest(db, items, texts, args, out_root, run_id))
            else:
                for item in items:
                    written.append(
                        _write_single(db, item, texts[item["id"]], args, out_root, run_id)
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

    print(f"完成：{len(written)} 个文件，用时 {elapsed_ms / 1000:.1f}s")
    for path in written:
        print(f"  + {path}")
    return 0


def _write_single(
    db: Db,
    item: DbRow,
    text: str,
    args: argparse.Namespace,
    out_root: Path,
    run_id: str,
) -> Path:
    segments = _segments(db, item["id"])
    summary = summarize(item["title"], text, segments, args.style)
    md = render_item(item, summary, style=args.style, tags=summary.keywords[:3] or None)
    path = write_markdown(out_root, item, md)
    db.add_summary(item_id=item["id"], run_id=run_id, style=args.style, content_md=md)
    db.set_item_status(item["id"], "summarized")
    return path


def _write_digest(
    db: Db,
    items: list,
    texts: dict[str, str],
    args: argparse.Namespace,
    out_root: Path,
    run_id: str,
) -> Path:
    entries = [
        DigestEntry(item, summarize(item["title"], texts[item["id"]], _segments(db, item["id"])))
        for item in items
    ]
    theme = args.theme or auto_theme(
        collection=args.collection, query=args.query, platform=_common_platform(items)
    )
    digest_id = new_ulid()
    created = to_iso_z(utc_now())
    md = build_digest(entries, theme=theme, digest_id=digest_id, created_at=created)
    fake_row = {
        "id": digest_id,
        "title": theme,
        "platform": _common_platform(items) or "mixed",
        "published_at": None,
        "imported_at": created,
    }
    path = write_markdown(out_root, fake_row, md, day=date_stamp(created))
    db.add_summary(item_id=None, run_id=run_id, style="digest", content_md=md)
    return path


def _common_platform(items: list) -> str:
    platforms = {item["platform"] for item in items}
    return platforms.pop() if len(platforms) == 1 else ""


# -- 选择 / 读取 -----------------------------------------------------------
def _select(db: Db, args: argparse.Namespace) -> list:
    if args.ids:
        found = []
        for token in args.ids:
            item = _resolve(db, token)
            if item is None:
                raise SystemExit(f"找不到条目：{token}")
            if item["id"] not in {x["id"] for x in found}:
                found.append(item)
        return found
    if args.collection:
        return db.list_items(collection_name=args.collection, limit=args.limit)
    if args.query:
        return db.list_items(query=args.query, limit=args.limit)
    raise SystemExit("需要 --ids、--collection 或 --query 之一来选择范围")


def _resolve(db: Db, token: str) -> object | None:
    item = db.get_item(token)
    if item is not None:
        return item
    rows = db.conn.execute(
        "SELECT * FROM items WHERE id LIKE ? ORDER BY imported_at DESC LIMIT 2",
        (f"%{token.lower()}",),
    ).fetchall()
    return rows[0] if len(rows) == 1 else None


def _load_texts(db: Db, items: list) -> dict[str, str]:
    texts: dict[str, str] = {}
    for item in items:
        row = db.get_text(item["id"])
        texts[item["id"]] = row["text"] if row else ""
    return texts


def _segments(db: Db, item_id: str) -> list[Segment]:
    return [
        Segment(start_ms=row["start_ms"] or 0, end_ms=row["end_ms"] or 0, text=row["text"])
        for row in db.get_segments(item_id)
    ]


def _open_db(args: argparse.Namespace) -> Db:
    if args.db:
        return Db(args.db)
    return Db(db_path(Path(args.data_root) if args.data_root else data_root()))


# -- 输出 ------------------------------------------------------------------
def _print_items(rows: list) -> None:
    if not rows:
        print("（空）")
        return
    print(f"{'id':26}  {'平台':10} {'时长':>8}  {'状态':12} 标题")
    for row in rows:
        print(
            f"{short_id(row['id']):8}  {row['platform']:10} {human_duration(row['duration_sec']):>8}"
            f"  {row['status']:12} {truncate(row['title'] or '', 40)}"
        )


class DbRow:
    """仅用于类型标注的占位；实际是 sqlite3.Row。"""


if __name__ == "__main__":
    sys.exit(main())
