"""限制与消耗（docs/05 §7）：先估算 → 再拦截；超限不静默放行。"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from .config import CHUNK_CHARS, Policy


class PolicyError(Exception):
    """超限且用户未确认时抛出。"""


@dataclass
class Estimate:
    count: int
    total_duration_sec: int
    chunked_items: int
    chunks: int
    llm_calls: int
    est_seconds: int
    output_files: int
    warnings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "count": self.count,
            "total_duration_sec": self.total_duration_sec,
            "chunked_items": self.chunked_items,
            "chunks": self.chunks,
            "llm_calls": self.llm_calls,
            "est_seconds": self.est_seconds,
            "output_files": self.output_files,
        }


@dataclass
class Decision:
    ok: bool
    needs_confirm: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def estimate(
    records: Sequence[Mapping],
    policy: Policy,
    style: str = "standard",
    t1_enabled: bool = False,
) -> Estimate:
    """records: 每项含 duration_sec / chars。"""
    count = len(records)
    total_duration = sum(int(r.get("duration_sec") or 0) for r in records)
    chunked = 0
    chunks = 0
    llm_calls = 0
    for record in records:
        chars = int(record.get("chars") or 0)
        if chars > policy.max_input_chars_per_item:
            chunked += 1
        item_chunks = max(1, math.ceil(chars / CHUNK_CHARS)) if chars else 1
        item_chunks = min(item_chunks, policy.max_chunks_per_item)
        chunks += item_chunks
        if t1_enabled:
            llm_calls += min(policy.max_llm_calls_per_item, item_chunks)
    if t1_enabled:
        est_seconds = count * 30
    else:
        est_seconds = max(1, int(count * 0.5 + total_duration * 0.002))
    output_files = 1 if style == "digest" else count
    warnings: list[str] = []
    if chunked:
        warnings.append(f"{chunked} 条超过 {policy.max_input_chars_per_item} 字，将分块抽取")
    return Estimate(
        count=count,
        total_duration_sec=total_duration,
        chunked_items=chunked,
        chunks=chunks,
        llm_calls=llm_calls,
        est_seconds=est_seconds,
        output_files=output_files,
        warnings=warnings,
    )


def check(
    records: Sequence[Mapping],
    policy: Policy,
    *,
    style: str = "standard",
    t1_enabled: bool = False,
    runs_today: int = 0,
    confirm: bool = False,
) -> Decision:
    errors: list[str] = []
    warnings: list[str] = []
    needs_confirm = False
    count = len(records)
    total_duration = sum(int(r.get("duration_sec") or 0) for r in records)
    max_total_sec = policy.max_total_duration_min * 60
    max_item_sec = policy.max_item_duration_min * 60

    if count == 0:
        errors.append("没有选中任何条目")
    if count > policy.max_items_per_run:
        errors.append(f"单次最多 {policy.max_items_per_run} 条，当前 {count} 条")
    if total_duration > max_total_sec:
        needs_confirm = True
        warnings.append(
            f"总时长 {total_duration // 60} 分钟，超过单次 {policy.max_total_duration_min} 分钟"
        )
    for record in records:
        duration = int(record.get("duration_sec") or 0)
        if duration > max_item_sec:
            title = str(record.get("title") or record.get("id") or "")[:30]
            errors.append(
                f"「{title}」时长 {duration // 60} 分钟，超过单条 {policy.max_item_duration_min}"
                " 分钟：请选分 P/章节"
            )
        chars = int(record.get("chars") or 0)
        if chars > policy.max_input_chars_per_item:
            item_chunks = math.ceil(chars / CHUNK_CHARS)
            if item_chunks > policy.max_chunks_per_item:
                warnings.append(
                    f"「{str(record.get('title') or '')[:20]}」正文 {chars} 字，将截断到"
                    f" {policy.max_chunks_per_item} 块"
                )
    if t1_enabled:
        est = estimate(records, policy, style, t1_enabled=True)
        if est.llm_calls > policy.max_llm_calls_per_run:
            errors.append(
                f"预计 T1 调用 {est.llm_calls} 次，超过上限 {policy.max_llm_calls_per_run} 次"
            )
    if runs_today >= policy.max_runs_per_day:
        errors.append(f"今天已运行 {runs_today} 次，达到每日上限 {policy.max_runs_per_day}")
    if needs_confirm and not confirm:
        errors.append("总时长超限，需二次确认（加 --yes 继续）")
    return Decision(ok=not errors, needs_confirm=needs_confirm, errors=errors, warnings=warnings)


def ensure_allowed(decision: Decision) -> None:
    if not decision.ok:
        raise PolicyError("；".join(decision.errors))
