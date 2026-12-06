"""维护：备份数据库（sqlite backup）与环境自检（doctor）。"""

from __future__ import annotations

import sqlite3
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from . import config
from .db import Db


def backup_database(
    db_file: str | Path,
    backups_dir: str | Path,
    *,
    keep: int = 7,
    stamp: str | None = None,
) -> Path:
    """用 sqlite3 backup API 复制（含 WAL），并只保留最近 keep 份。"""
    db_file = Path(db_file)
    if not db_file.exists():
        raise FileNotFoundError(f"数据库不存在：{db_file}")
    backups_dir = Path(backups_dir)
    backups_dir.mkdir(parents=True, exist_ok=True)
    stamp = stamp or datetime.now().strftime("%Y%m%d-%H%M%S")
    target = backups_dir / f"infosort-{stamp}.db"
    source = sqlite3.connect(f"file:{db_file}?mode=ro", uri=True)
    try:
        destination = sqlite3.connect(target)
        try:
            source.backup(destination)
        finally:
            destination.close()
    finally:
        source.close()
    prune_backups(backups_dir, keep)
    return target


def prune_backups(backups_dir: str | Path, keep: int = 7) -> list[Path]:
    files = sorted(
        Path(backups_dir).glob("infosort-*.db"),
        key=lambda item: item.stat().st_mtime,
        reverse=True,
    )
    removed: list[Path] = []
    for old in files[max(keep, 1) :]:
        old.unlink(missing_ok=True)
        removed.append(old)
    return removed


@dataclass
class Check:
    name: str
    status: str  # ok / warn / fail
    detail: str


def run_checks(root: str | Path) -> list[Check]:
    root = Path(root)
    checks: list[Check] = []
    py_ok = sys.version_info >= (3, 12)
    checks.append(Check("Python", "ok" if py_ok else "fail", sys.version.split()[0]))

    try:
        root.mkdir(parents=True, exist_ok=True)
        probe = root / ".write-test"
        probe.write_text("x", encoding="utf-8")
        probe.unlink()
        checks.append(Check("数据目录可写", "ok", str(root)))
    except OSError as exc:
        checks.append(Check("数据目录可写", "fail", str(exc)))

    db_file = config.db_path(root)
    if db_file.exists():
        try:
            with Db(db_file) as db:
                items = db.conn.execute("SELECT COUNT(*) AS n FROM items").fetchone()["n"]
                fts = db.conn.execute("SELECT COUNT(*) AS n FROM items_fts").fetchone()["n"]
            checks.append(Check("SQLite / FTS5", "ok", f"items={items} fts_rows={fts}"))
        except sqlite3.Error as exc:
            checks.append(Check("SQLite / FTS5", "fail", str(exc)))
    else:
        checks.append(Check("SQLite / FTS5", "warn", "数据库还没创建（先 import）"))

    templates = config.templates_dir()
    missing = [
        name
        for name in ("brief.md.j2", "standard.md.j2", "digest.md.j2")
        if not (templates / name).exists()
    ]
    checks.append(
        Check(
            "模板",
            "ok" if not missing else "fail",
            str(templates) if not missing else f"{templates} 缺少 {missing}",
        )
    )

    dist = config.frontend_dist() / "index.html"
    checks.append(
        Check(
            "Web UI",
            "ok" if dist.exists() else "warn",
            str(dist) if dist.exists() else "未构建（cd frontend && npm run build）",
        )
    )

    from .summarize import t1

    ollama = t1.available()
    checks.append(
        Check(
            "T1 Ollama",
            "ok" if ollama else "warn",
            config.ollama_url() if ollama else f"{config.ollama_url()}（不可用，自动降级 T0）",
        )
    )

    from . import asr

    if not asr.available():
        checks.append(Check("ASR（可选）", "warn", "未安装：uv sync --extra asr"))
    else:
        asr_path = config.asr_dir()
        local_model = Path(config.asr_model())
        has_model = local_model.is_dir() or any(asr_path.glob("*"))
        checks.append(
            Check(
                "ASR（可选）",
                "ok" if has_model else "warn",
                f"faster-whisper 已装；模型 {config.asr_model()}（{asr_path}）"
                if has_model
                else f"faster-whisper 已装；模型未下载（{asr_path}）",
            )
        )

    try:
        out = config.output_dir(root)
        out.mkdir(parents=True, exist_ok=True)
        probe = out / ".write-test"
        probe.write_text("x", encoding="utf-8")
        probe.unlink()
        checks.append(Check("输出目录可写", "ok", str(out)))
    except OSError as exc:
        checks.append(Check("输出目录可写", "fail", str(exc)))
    return checks


def exit_code(checks: list[Check]) -> int:
    return 1 if any(check.status == "fail" for check in checks) else 0
