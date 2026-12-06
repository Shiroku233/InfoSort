"""Markdown 渲染：frontmatter（docs/05 §8）+ brief/standard/digest 模板（docs/06）。

模板保持简单：句子/时间戳/来源行在 Python 里拼好，模板只负责版式，避免空白控制出错。
输出长度按 docs/09 §3 收敛：超限时优先丢分节、再丢要点（至少保留 3 条）。
"""

from __future__ import annotations

import sqlite3
from typing import Any

import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined

from .config import MAX_OUTPUT_CHARS, MAX_OUTPUT_CHARS_T1, templates_dir
from .summarize.t0 import T0Result
from .text import timestamp_url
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
    transcript_lines: list[dict[str, Any]] | None = None,
    frames: list[dict] | None = None,
) -> str:
    created = created_at or to_iso_z(utc_now())
    is_note = model != "none" and style in {"standard", "brief"}
    template = _environment().get_template("note.md.j2" if is_note else f"{style}.md.j2")
    base_url = item["url"] if item["platform"] == "bilibili" else ""
    points = [_with_ts(point.text, point.ts, point.ts_ms, base_url) for point in summary.points]
    sections = [
        {"label": section.label, "text": section.text, "ts": section.ts}
        for section in summary.sections
    ]
    topics = [
        {
            "title": topic.title,
            "intro": topic.intro,
            "points": [
                _with_ts(point.text, point.ts, point.ts_ms, base_url) for point in topic.points
            ],
        }
        for topic in summary.topics
    ]
    quote_text = (
        _with_ts(summary.quote.text, summary.quote.ts, summary.quote.ts_ms, base_url)
        if summary.quote
        else ""
    )
    paragraphs = transcript_lines or []
    transcript = [
        {
            "text": paragraph.get("text", "") if isinstance(paragraph, dict) else str(paragraph),
            "images": [],
        }
        for paragraph in paragraphs
    ]
    leftover_frames = list(frames or [])
    if transcript and leftover_frames:
        attached: list[dict] = []
        for frame in leftover_frames:
            ms = frame.get("ms")
            index: int | None = None
            if ms is not None:
                for position, paragraph in enumerate(paragraphs):
                    start, end = paragraph.get("start_ms"), paragraph.get("end_ms")
                    if start is not None and end is not None and start <= ms <= end:
                        index = position
                        break
                if index is None:
                    index = min(
                        range(len(paragraphs)),
                        key=lambda pos: abs((paragraphs[pos].get("start_ms") or 0) - ms),
                    )
            if index is not None:
                transcript[index]["images"].append(frame)
                attached.append(frame)
        leftover_frames = [frame for frame in leftover_frames if frame not in attached]
    base_context = {
        "title": item["title"] or "无标题",
        "one_liner": summary.one_liner,
        "background": summary.background or summary.one_liner,
        "topics": topics,
        "actions": summary.actions,
        "terms": summary.terms,
        "caveats": summary.limitations,
        "quote_text": quote_text,
        "limitations": summary.limitations,
        "platform": item["platform"],
        "source_url": item["url"] or "",
        "author": item["author"] or "",
        "author_suffix": f" · {item['author']}" if item["author"] else "",
        "duration": _duration_text(item["duration_sec"]),
        "model": model,
        "engine": "T0 抽取式" if model == "none" else "T1 本地模型",
        "transcript": transcript,
        "leftover_frames": leftover_frames,
        "created_at": local_display(created),
    }
    body = _render(template, base_context, points, sections)
    limits = MAX_OUTPUT_CHARS if model == "none" else MAX_OUTPUT_CHARS_T1
    limit = limits.get(style)
    if limit:
        while len(body) > limit and not summary.topics:
            if model == "none":
                if sections:
                    sections.pop()
                elif len(points) > 3:
                    points.pop()
                else:
                    break
            else:  # T1：优先保留「关键内容」分节，先砍要点
                if len(points) > 3:
                    points.pop()
                elif len(sections) > 1:
                    sections.pop()
                else:
                    break
            body = _render(template, base_context, points, sections)
    front = frontmatter(
        item_frontmatter(item, style=style, created_at=created, model=model, tags=tags)
    )
    return f"{front}\n{body.lstrip()}"


def _render(template: Any, base: dict, points: list[str], sections: list[dict]) -> str:
    return template.render(
        **base,
        points=points,
        sections=sections,
        facts=points,
        steps=sections,
    )


def _with_ts(text: str, ts: str, ts_ms: int | None = None, base_url: str = "") -> str:
    if not ts:
        return text
    if base_url and ts_ms is not None:
        label = ts.strip("[]")
        return f"{text}（[[{label}]]({timestamp_url(base_url, ts_ms // 1000)})）"
    return f"{text}（{ts}）"


def _duration_text(seconds: Any) -> str:
    from .text import human_duration

    return human_duration(int(seconds)) if seconds else "未知"
