"""Markdown 渲染：frontmatter（docs/05 §8）+ brief/standard/digest 模板（docs/06）。

模板保持简单：句子/时间戳/来源行在 Python 里拼好，模板只负责版式，避免空白控制出错。
"""

from __future__ import annotations

import sqlite3
from typing import Any

import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined

from .config import templates_dir
from .summarize.t0 import T0Result
from .timeutil import local_display, to_iso_z, utc_now

_env: Environment | None = None


def _environment() -> Environment:
    global _env
    if _env is None:
        _env = Environment(
            loader=FileSystemLoader(str(templates_dir())),
            autoescape=False,
            trim_blocks=True,
            lstrip_blocks=False,
            undefined=StrictUndefined,
            keep_trailing_newline=True,
        )
    return _env


def environment() -> Environment:
    """供 digest 等模块复用同一个 Jinja 环境。"""
    return _environment()


def frontmatter(fields: dict[str, Any]) -> str:
    body = yaml.safe_dump(fields, allow_unicode=True, sort_keys=False, default_flow_style=False)
    return f"---\n{body}---\n"


def item_frontmatter(
    item: sqlite3.Row,
    *,
    style: str,
    created_at: str | None = None,
    model: str = "none",
    tags: list[str] | None = None,
) -> dict[str, Any]:
    created = created_at or to_iso_z(utc_now())
    data: dict[str, Any] = {
        "infosort_id": item["id"],
        "source": item["platform"],
        "source_url": item["url"] or "",
        "title": item["title"] or "",
    }
    if item["author"]:
        data["author"] = item["author"]
    if item["duration_sec"]:
        data["duration_sec"] = int(item["duration_sec"])
    if item["published_at"]:
        data["published_at"] = local_display(item["published_at"])
    data["imported_at"] = local_display(item["imported_at"])
    data["summary_style"] = style
    data["model"] = model
    data["created_at"] = local_display(created)
    if tags:
        data["tags"] = tags
    return data


def render_item(
    item: sqlite3.Row,
    summary: T0Result,
    *,
    style: str = "standard",
    created_at: str | None = None,
    model: str = "none",
    tags: list[str] | None = None,
) -> str:
    created = created_at or to_iso_z(utc_now())
    template = _environment().get_template(f"{style}.md.j2")
    context = {
        "title": item["title"] or "无标题",
        "one_liner": summary.one_liner,
        "points": [_with_ts(point.text, point.ts) for point in summary.points],
        "sections": [
            {"label": section.label, "text": section.text} for section in summary.sections
        ],
        "quote_text": _with_ts(summary.quote.text, summary.quote.ts) if summary.quote else "",
        "limitations": summary.limitations,
        "platform": item["platform"],
        "source_url": item["url"] or "",
        "author": item["author"] or "",
        "author_suffix": f" · {item['author']}" if item["author"] else "",
        "duration": _duration_text(item["duration_sec"]),
        "model": model,
        "created_at": local_display(created),
    }
    body = template.render(**context)
    front = frontmatter(
        item_frontmatter(item, style=style, created_at=created, model=model, tags=tags)
    )
    return f"{front}\n{body.lstrip()}"


def _with_ts(text: str, ts: str) -> str:
    return f"{text}（{ts}）" if ts else text


def _duration_text(seconds: Any) -> str:
    from .text import human_duration

    return human_duration(int(seconds)) if seconds else "未知"
