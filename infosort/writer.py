"""Markdown 写出：文件名规则 + 不覆盖（docs/05 §6）。"""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from .ids import short_id
from .text import sanitize_filename
from .timeutil import date_stamp, today_stamp

ItemRow = sqlite3.Row | Mapping[str, Any]


def build_filename(item: ItemRow, day: str | None = None) -> str:
    date_part = day or date_stamp(item["published_at"] or item["imported_at"])
    safe_title = sanitize_filename(item["title"] or "无标题")
    return f"{date_part} - {safe_title} [{item['platform']}-{short_id(item['id'])}].md"


def write_markdown(
    output_root: str | Path,
    item: ItemRow,
    content: str,
    day: str | None = None,
    folder_day: str | None = None,
) -> Path:
    """写入 <output>/<生成日期>/<YYYY-MM-DD - 标题 [平台-短id]>.md；不覆盖。

    文件名日期用发布时间（没有则导入时间）；文件夹用生成当天，避免按发布时间散落。
    """
    file_day = day or date_stamp(item["published_at"] or item["imported_at"])
    target_dir = Path(output_root) / (folder_day or today_stamp())
    target_dir.mkdir(parents=True, exist_ok=True)
    path = target_dir / build_filename(item, file_day)
    path = _unique_path(path)
    path.write_text(content, encoding="utf-8", newline="\n")
    return path


def _unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    stem, suffix = path.stem, path.suffix
    candidate = path.with_name(f"{stem}.new{suffix}")
    counter = 2
    while candidate.exists():
        candidate = path.with_name(f"{stem}.new-{counter}{suffix}")
        counter += 1
    return candidate
