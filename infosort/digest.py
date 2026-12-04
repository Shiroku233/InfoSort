"""digest：多条小批量汇总（docs/06 §5）；主题按收藏夹/筛选自动生成。"""

from __future__ import annotations

import sqlite3
from collections import Counter
from dataclasses import dataclass, field

from .ids import new_ulid
from .render import environment, frontmatter
from .summarize.t0 import T0Result
from .text import human_duration
from .timeutil import date_stamp, local_display, to_iso_z, utc_now


@dataclass
class DigestEntry:
    item: sqlite3.Row
    summary: T0Result


@dataclass
class DigestTheme:
    name: str
    items: list[str] = field(default_factory=list)


def build_digest(
    entries: list[DigestEntry],
    *,
    theme: str,
    style: str = "digest",
    created_at: str | None = None,
    digest_id: str | None = None,
) -> str:
    created = created_at or to_iso_z(utc_now())
    total_duration = sum(int(e.item["duration_sec"] or 0) for e in entries)
    platforms = {e.item["platform"] for e in entries}
    topics = _themes(entries)
    duration_hint = f"共 {total_duration // 60} 分钟" if total_duration else "时长未标注"
    if topics and topics[0].name != "主题分散":
        hint = "、".join(topic.name for topic in topics[:2])
        one_liner = f"这 {len(entries)} 条内容{duration_hint}，主题集中在 {hint}。"
    else:
        one_liner = f"这 {len(entries)} 条内容{duration_hint}，主题较分散。"
    points = [
        f"{index}. **{e.item['title'] or '无标题'}** — {e.summary.one_liner}"
        + (f"（[{e.item['platform']}]({e.item['url']})）" if e.item["url"] else "")
        for index, e in enumerate(entries, start=1)
    ]
    themes = [f"- **{topic.name}**：{'、'.join(topic.items)}" for topic in topics]
    gaps = _gaps(entries)
    suggestions = [
        f"{e.item['title'] or '无标题'}：{e.summary.one_liner}"
        for e in sorted(entries, key=lambda entry: entry.summary.strength, reverse=True)[:3]
    ]
    table = [
        "| {title} | {platform} | {duration} | {one_liner} |".format(
            title=_cell(e.item["title"] or "无标题"),
            platform=e.item["platform"],
            duration=human_duration(e.item["duration_sec"]),
            one_liner=_cell(e.summary.one_liner),
        )
        for e in entries
    ]
    context = {
        "theme": theme,
        "one_liner": one_liner,
        "points": points,
        "themes": themes,
        "gaps": gaps,
        "suggestions": suggestions,
        "table": table,
        "created_at": local_display(created),
        "model": "none",
    }
    body = environment().get_template("digest.md.j2").render(**context)
    data = {
        "infosort_id": digest_id or new_ulid(),
        "source": next(iter(platforms)) if len(platforms) == 1 else "mixed",
        "source_url": (entries[0].item["url"] or "") if len(entries) == 1 else "",
        "title": theme,
        "imported_at": local_display(created),
        "summary_style": style,
        "model": "none",
        "created_at": local_display(created),
    }
    return f"{frontmatter(data)}\n{body.lstrip()}"


def auto_theme(
    *,
    collection: str | None = None,
    query: str | None = None,
    platform: str | None = None,
) -> str:
    """已定决策：单收藏夹 → 收藏夹名；筛选 → 平台 · 条件；否则日期。"""
    if collection:
        return collection
    if query:
        prefix = platform or "全部"
        return f"{prefix} · {query}"
    return f"小批量摘要 · {date_stamp(None)}"


def _themes(entries: list[DigestEntry]) -> list[DigestTheme]:
    counter: Counter[str] = Counter()
    for entry in entries:
        for keyword in entry.summary.keywords[:3]:
            counter[keyword] += 1
    themes: list[DigestTheme] = []
    for keyword, count in counter.most_common(6):
        if count < 2:
            continue
        names = [e.item["title"] for e in entries if keyword in e.summary.keywords]
        themes.append(DigestTheme(name=keyword, items=names[:5]))
        if len(themes) >= 3:
            break
    if not themes:
        themes = [DigestTheme(name="主题分散", items=[e.item["title"] for e in entries][:5])]
    return themes


def _gaps(entries: list[DigestEntry]) -> list[str]:
    seen: list[str] = []
    for entry in entries:
        for limitation in entry.summary.limitations:
            if limitation not in seen:
                seen.append(limitation)
    return seen[:4]


def _cell(text: str) -> str:
    return (text or "").replace("|", "\\|")
