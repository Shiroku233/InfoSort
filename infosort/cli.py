"""命令行：导入 → 库/搜索 → 估算/拦截 → 生成 md；另含本地 Web 服务入口。
用法：
    uv run python -m infosort import .demo/samples
    uv run python -m infosort list
    uv run python -m infosort summarize --ids <id> --style standard
    uv run python -m infosort serve
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from . import __version__, importers, log, maintenance
from .config import Policy, asr_model, data_root, db_path, output_dir, t1_model
from .db import Db
from .ingest import ingest
from .policy import PolicyError
from .service import execute_run, plan
from .text import human_duration, truncate


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        parser.print_help()
        return 1
    try:
        log.setup(_root(args))
    except OSError as exc:
        print(f"警告：日志目录不可写（{exc}），继续运行。", file=sys.stderr)
    handler = {
        "import": _cmd_import,
        "list": _cmd_list,
        "search": _cmd_search,
        "show": _cmd_show,
        "summarize": _cmd_summarize,
        "stats": _cmd_stats,
        "collections": _cmd_collections,
        "backup": _cmd_backup,
        "doctor": _cmd_doctor,
        "asr": _cmd_asr,
        "serve": _cmd_serve,
    }[args.command]
    try:
        return handler(args)
    except KeyboardInterrupt:
        print("\n已取消；已完成的结果保留。")
        return 130


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="infosort", description="把收藏变成可编辑的 Markdown 摘要"
    )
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
    p_sum.add_argument("--status", help="按状态选择（ready/needs_text/summarized）")
    p_sum.add_argument("--style", choices=["brief", "standard", "digest"], default="standard")
    p_sum.add_argument("--theme", help="digest 标题（默认按收藏夹/筛选自动生成）")
    p_sum.add_argument("--out", help="输出目录（默认 数据目录/output）")
    p_sum.add_argument(
        "--t1", action="store_true", help="同时用本地 Ollama 提炼（不可用自动降级 T0）"
    )
    p_sum.add_argument("--yes", action="store_true", help="超限二次确认")
    p_sum.add_argument("--dry-run", action="store_true", help="只估算，不执行")
    p_sum.add_argument("--limit", type=int, default=100, help="选择上限（仍受 20 条策略限制）")

    sub.add_parser("stats", help="库统计")

    sub.add_parser("collections", help="列出收藏夹与条目数")

    p_backup = sub.add_parser("backup", help="备份 infosort.db 到 <数据目录>/backups")
    p_backup.add_argument("--keep", type=int, default=7, help="保留最近 N 份（默认 7）")

    sub.add_parser("doctor", help="环境自检（Python/数据库/模板/UI/Ollama）")

    p_asr = sub.add_parser("asr", help="本地 ASR：音频/视频 → 字幕（可选，需 uv sync --extra asr）")
    p_asr.add_argument("media", help="本地音频/视频文件")
    p_asr.add_argument("--item", help="把结果写回该条目（id 或短后缀）")
    p_asr.add_argument("--lang", default="zh", help="语言（默认 zh）")
    p_asr.add_argument("--model", help="模型尺寸（默认 medium，可用 INFOSORT_ASR_MODEL 覆盖）")
    p_asr.add_argument("--out-srt", help="同时写出 .srt 文件")

    p_serve = sub.add_parser("serve", help="启动本地 Web/API（127.0.0.1）")
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8765)
    return parser


# -- 命令 ------------------------------------------------------------------
def _cmd_import(args: argparse.Namespace) -> int:
    result = importers.load(Path(args.path))
    with _open_db(args) as db:
        stats = ingest(db, result, args.path)
        rows = db.list_items(limit=args.preview)
        counts = {
            row["status"]: row["n"]
            for row in db.conn.execute("SELECT status, COUNT(*) AS n FROM items GROUP BY status")
        }
    print(
        f"导入完成：{stats.total} 条，新增 {stats.created}，补全文本 {stats.upgraded}，"
        f"标回缺字幕 {stats.downgraded}，重复跳过 {stats.skipped}"
    )
    print("库内：" + "，".join(f"{key}={value}" for key, value in sorted(counts.items())))
    log.get_logger().info(
        "import created=%d skipped=%d needs_text=%d",
        stats.created,
        stats.skipped,
        stats.needs_text,
    )
    for warning in stats.warnings:
        print(f"  ! {warning}")
    if stats.created:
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
        print(
            f"{item['title']}\n  id: {item['id']}  platform: {item['platform']}  status: {item['status']}"
        )
        print(
            f"  url: {item['url']}\n  author: {item['author'] or '-'}  duration: {human_duration(item['duration_sec'])}"
        )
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
        est, decision = plan(
            db, items, policy, style=args.style, t1_enabled=args.t1, confirm=args.yes
        )
        duration_text = human_duration(est.total_duration_sec) if est.total_duration_sec else "未知"
        print(
            f"选中 {est.count} 条 · 总时长 {duration_text}"
            f" · 分块 {est.chunks} · 预计 {est.est_seconds}s · 输出 {est.output_files} 个文件"
        )
        for warning in [*est.warnings, *decision.warnings]:
            print(f"  ! {warning}")
        for error in decision.errors:
            print(f"  x {error}")
        if args.dry_run:
            return 0 if decision.ok else 2
        if not decision.ok:
            return 2

        out_root = Path(args.out) if args.out else output_dir(_root(args))
        try:
            outcome = execute_run(
                db,
                items,
                style=args.style,
                out_root=out_root,
                theme=args.theme,
                t1=args.t1,
                policy=policy,
                confirmed=True,
                selection={
                    "mode": "items" if args.ids else "collection" if args.collection else "filter",
                    "item_ids": [item["id"] for item in items],
                    "description": args.collection or args.query or f"{len(items)} 条手动勾选",
                },
            )
        except PolicyError as exc:
            print(f"  x {exc}")
            return 2

    print(f"完成：{len(outcome.paths)} 个文件，用时 {outcome.elapsed_ms / 1000:.1f}s")
    if args.t1:
        if outcome.t1_available:
            print(
                f"T1：改写 {outcome.t1_used} 条，降级 T0 {outcome.t1_fallback} 条"
                f"（模型 {t1_model()}）"
            )
        else:
            print("T1：Ollama 不可用，已全部降级 T0（不影响主流程）")
    for path in outcome.paths:
        print(f"  + {path}")
    return 0


def _cmd_collections(args: argparse.Namespace) -> int:
    with _open_db(args) as db:
        rows = db.conn.execute(
            "SELECT c.name, c.platform, COUNT(i.id) AS n FROM collections c"
            " LEFT JOIN items i ON i.collection_id = c.id"
            " GROUP BY c.id ORDER BY n DESC, c.name"
        ).fetchall()
    if not rows:
        print("（还没有收藏夹；导入 BiliShelf JSON/CSV 后会出现）")
        return 0
    print(f"{'收藏夹':30} {'平台':10} 条目")
    for row in rows:
        print(f"{truncate(row['name'], 28):30} {row['platform']:10} {row['n']}")
    return 0


def _cmd_backup(args: argparse.Namespace) -> int:
    root = _root(args)
    try:
        target = maintenance.backup_database(db_path(root), root / "backups", keep=args.keep)
    except FileNotFoundError as exc:
        print(f"备份失败：{exc}")
        return 1
    print(f"已备份：{target}")
    print(f"保留最近 {args.keep} 份（{root / 'backups'}）")
    return 0


def _cmd_doctor(args: argparse.Namespace) -> int:
    checks = maintenance.run_checks(_root(args))
    for check in checks:
        print(f"[{check.status:4}] {check.name}：{check.detail}")
    code = maintenance.exit_code(checks)
    if code:
        print("有失败项，先修再跑（warn 不影响使用）。")
    else:
        print("自检通过（warn 项不影响使用）。")
    return code


def _cmd_asr(args: argparse.Namespace) -> int:
    from . import asr

    try:
        segments = asr.transcribe(Path(args.media), model_size=args.model, language=args.lang)
    except asr.AsrUnavailable as exc:
        print(f"ASR 不可用：{exc}")
        return 1
    text = asr.segments_to_text(segments)
    print(f"识别完成：{len(segments)} 段，{len(text)} 字（模型 {args.model or asr_model()}）")
    if args.out_srt:
        target = Path(args.out_srt)
        target.write_text(asr.to_srt(segments), encoding="utf-8")
        print(f"SRT：{target}")
    if args.item:
        with _open_db(args) as db:
            item = _resolve(db, args.item)
            if item is None:
                print(f"找不到条目：{args.item}")
                return 1
            db.set_text(item["id"], "subtitle", text, args.lang)
            db.add_segments(item["id"], segments)
            db.conn.execute(
                "UPDATE items SET status='ready', content_type='subtitle' WHERE id=?",
                (item["id"],),
            )
            db.conn.commit()
            db.index_item(item["id"], item["title"], text)
            print(f"已写回条目：{item['id']}（状态 ready，{len(segments)} 段字幕）")
        return 0
    for segment in segments[:20]:
        print(f"[{human_duration(segment.start_ms // 1000)}] {segment.text}")
    if len(segments) > 20:
        print(f"… 还有 {len(segments) - 20} 段（可加 --out-srt 导出）")
    return 0


def _cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    from .web import create_app

    app = create_app(_root(args))
    print(f"InfoSort 本地服务：http://{args.host}:{args.port}  （数据目录 {_root(args)}）")
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")
    return 0


# -- 选择 / 读取 -----------------------------------------------------------
def _select(db: Db, args: argparse.Namespace) -> list[sqlite3.Row]:
    if args.ids:
        found: list[sqlite3.Row] = []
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
    if getattr(args, "status", None):
        return db.list_items(status=args.status, limit=args.limit)
    raise SystemExit("需要 --ids、--collection、--query 或 --status 之一来选择范围")


def _resolve(db: Db, token: str) -> sqlite3.Row | None:
    item = db.get_item(token)
    if item is not None:
        return item
    rows = db.conn.execute(
        "SELECT * FROM items WHERE id LIKE ? ORDER BY imported_at DESC LIMIT 2",
        (f"%{token.lower()}",),
    ).fetchall()
    return rows[0] if len(rows) == 1 else None


def _root(args: argparse.Namespace) -> Path:
    return Path(args.data_root) if args.data_root else data_root()


def _open_db(args: argparse.Namespace) -> Db:
    if args.db:
        return Db(args.db)
    return Db(db_path(_root(args)))


# -- 输出 ------------------------------------------------------------------
def _print_items(rows: list[sqlite3.Row]) -> None:
    if not rows:
        print("（空）")
        return
    print(f"{'id':8}  {'平台':10} {'时长':>8}  {'状态':12} 标题")
    for row in rows:
        print(
            f"{row['id'][-8:].lower():8}  {row['platform']:10} {human_duration(row['duration_sec']):>8}"
            f"  {row['status']:12} {truncate(row['title'] or '', 40)}"
        )


if __name__ == "__main__":
    sys.exit(main())
