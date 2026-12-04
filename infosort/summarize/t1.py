"""T1 本地模型（Ollama）：把字幕/正文提炼成「知识笔记」（map-reduce）。

约束（docs/04 §3.3、docs/09 §3）：只连本机；单条 ≤4 次调用；超时/不可用/输出不合法
一律抛 T1Unavailable，由调用方降级 T0。时间戳只能来自输入字幕，模型不得编造。
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, replace

import httpx

from ..config import ollama_url, t1_model
from ..subtitles import Segment
from ..text import split_sentences, truncate
from .t0 import Point, Section, T0Result, summarize

MAX_POINTS = {"brief": 5, "standard": 8, "digest": 8}
CHUNK_CHARS = 6000
MAX_POINTS_PER_CHUNK = 6

_TS = re.compile(r"\[?(\d{1,2}):(\d{2})(?::(\d{2}))?\]?")
_PUNCT = re.compile(r"[\s，。！？、；：\"'（）()\[\]【】,.!?;:]+")


class T1Unavailable(Exception):
    """Ollama 不可用、超时或输出不合法；调用方应降级 T0。"""


@dataclass
class AnalyzeOutcome:
    result: T0Result
    calls: int


def available(timeout: float = 1.0) -> bool:
    """探活：GET /api/tags，1 秒超时，失败即视为不可用（不阻塞主流程）。"""
    try:
        response = httpx.get(f"{ollama_url()}/api/tags", timeout=timeout)
        return response.status_code == 200
    except Exception:  # noqa: BLE001 - 任何连接问题都按不可用处理
        return False


def analyze(
    title: str,
    text: str,
    segments: list[Segment] | None = None,
    style: str = "standard",
    *,
    model: str | None = None,
    timeout: float = 180.0,
    max_calls: int = 4,
) -> AnalyzeOutcome:
    """字幕 → 分块 → 每块提炼 JSON 要点 → 合并；调用次数 ≤ max_calls。"""
    text = (text or "").strip()
    if not text:
        raise T1Unavailable("没有可提炼的文本")
    model = model or t1_model()
    base = summarize(title, text, segments, style)  # T0 提供原话/局限/关键词
    lines = _timestamped_lines(text, segments)
    chunks = _chunk_lines(lines, max_calls)
    points: list[tuple[str, int | None]] = []
    sections: list[Section] = []
    for index, chunk in enumerate(chunks):
        prompt = build_map_prompt(title, chunk["lines"], index + 1, len(chunks))
        data = _call(prompt, model, timeout)
        parsed = _parse_map(data)
        for item in parsed["points"]:
            points.append((item["text"], item["ts_ms"] or chunk["start_ms"]))
        if parsed["summary"]:
            sections.append(
                Section(
                    label=_label(chunk["start_ms"]),
                    text=truncate(parsed["summary"], 220),
                    ts=_label(chunk["start_ms"]),
                )
            )
    merged = _merge_points(points, MAX_POINTS.get(style, 8))
    if not merged:
        raise T1Unavailable("模型没有产出可用要点")
    one_liner = _one_liner(sections, merged, base)
    return AnalyzeOutcome(
        result=replace(
            base,
            one_liner=one_liner,
            points=merged,
            sections=sections or base.sections,
            strength=3.0,
        ),
        calls=len(chunks),
    )


# -- prompt / 解析 ---------------------------------------------------------
def build_map_prompt(title: str, lines: list[str], index: int, total: int) -> str:
    body = "\n".join(lines)
    return (
        "你在为一条中文视频写学习笔记。下面是带时间戳的字幕片段"
        f"（第 {index}/{total} 段）。\n"
        "要求：\n"
        "1. 只提取对理解内容有用的信息：结论、方法、步骤、数字、术语；\n"
        "2. 不要复述“大家好/我们来看/这个那个”等口语和填充词；\n"
        "3. 每条要点 ≤80 字，保留数字和专有名词；\n"
        "4. 时间戳必须从下面原文里选，不得编造；\n"
        "5. summary 用 2–4 句书面语概括这一段。\n"
        f"标题：{title}\n"
        f"字幕：\n{body}\n"
        '只输出 JSON：{"summary": "...", "points": [{"text": "...", "t": "mm:ss"}]}'
    )


def build_prompt(result: T0Result, title: str, style: str) -> str:  # 兼容旧接口
    points = "\n".join(f"[{index}] {point.text}" for index, point in enumerate(result.points))
    return (
        "只能使用下面要点里的事实，不得编造；输出 JSON。\n"
        f"标题：{title}\n一句话：{result.one_liner}\n要点：\n{points}\n"
        f"风格：{style}"
    )


def _call(prompt: str, model: str, timeout: float) -> dict:
    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "format": "json",
        "options": {"temperature": 0.2, "num_ctx": 8192},
    }
    try:
        response = httpx.post(f"{ollama_url()}/api/generate", json=payload, timeout=timeout)
        response.raise_for_status()
        return response.json()
    except Exception as exc:
        raise T1Unavailable(str(exc)) from exc


def _parse_map(data: dict) -> dict:
    raw = data.get("response", "")
    if not isinstance(raw, str) or not raw.strip():
        raise T1Unavailable("模型返回为空")
    text = raw.strip()
    if text.startswith("```"):
        text = "\n".join(line for line in text.splitlines() if not line.strip().startswith("```"))
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        raise T1Unavailable(f"模型输出不是合法 JSON：{exc}") from exc
    if not isinstance(parsed, dict):
        raise T1Unavailable("模型输出不是 JSON 对象")

    points: list[dict] = []
    for raw_point in parsed.get("points", [])[:MAX_POINTS_PER_CHUNK]:
        if isinstance(raw_point, str):
            raw_point = {"text": raw_point}
        if not isinstance(raw_point, dict):
            continue
        point_text = str(raw_point.get("text") or "").strip()
        if not point_text or len(point_text) > 120:
            continue
        points.append({"text": point_text, "ts_ms": _parse_ts(raw_point.get("t"))})
    summary = str(parsed.get("summary") or "").strip()
    return {"summary": summary, "points": points}


def _parse_ts(value: object) -> int | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value * 1000) if value < 100_000 else int(value)
    match = _TS.search(str(value))
    if not match:
        return None
    first, second, third = match.groups()
    if third is None:
        return (int(first) * 60 + int(second)) * 1000
    return (int(first) * 3600 + int(second) * 60 + int(third)) * 1000


# -- 分块 / 合并 -----------------------------------------------------------
def _timestamped_lines(text: str, segments: list[Segment] | None) -> list[tuple[int | None, str]]:
    lines: list[tuple[int | None, str]] = []
    if segments:
        for segment in segments:
            sentence = " ".join(segment.text.split())
            if sentence:
                lines.append((segment.start_ms, sentence))
        return lines
    for sentence in split_sentences(text):
        lines.append((None, sentence))
    return lines


def _chunk_lines(lines: list[tuple[int | None, str]], max_calls: int) -> list[dict]:
    total = sum(len(line) + 1 for _, line in lines)
    if total == 0:
        raise T1Unavailable("没有可提炼的文本")
    calls = max(1, min(max_calls, 4))
    size = min(CHUNK_CHARS, max(1200, -(-total // calls)))
    chunks: list[dict] = []
    current: list[str] = []
    current_len = 0
    start_ms = lines[0][0] if lines else None
    for ts_ms, line in lines:
        rendered = f"[{_clock(ts_ms)}] {line}" if ts_ms is not None else line
        if current and current_len + len(rendered) + 1 > size:
            chunks.append({"lines": current, "start_ms": start_ms})
            current = []
            current_len = 0
            start_ms = ts_ms
        current.append(rendered)
        current_len += len(rendered) + 1
    if current:
        chunks.append({"lines": current, "start_ms": start_ms})
    return chunks[:calls]


def _merge_points(points: list[tuple[str, int | None]], limit: int) -> list[Point]:
    merged: list[Point] = []
    seen: set[str] = set()
    for text, ts_ms in points:
        key = _PUNCT.sub("", text)
        if not key or key in seen:
            continue
        if any(_similar(text, point.text) for point in merged):
            continue
        seen.add(key)
        merged.append(
            Point(
                text=truncate(text, 90),
                ts=f"[{_clock(ts_ms)}]" if ts_ms is not None else "",
                ts_ms=ts_ms,
            )
        )
        if len(merged) >= limit:
            break
    return merged


def _similar(a: str, b: str) -> bool:
    sa, sb = set(_PUNCT.sub("", a)), set(_PUNCT.sub("", b))
    if not sa or not sb:
        return False
    return len(sa & sb) / len(sa | sb) > 0.8


def _one_liner(sections: list[Section], points: list[Point], base: T0Result) -> str:
    if sections:
        first = split_sentences(sections[0].text)
        if first:
            return truncate(first[0], 60)
    if points:
        return truncate(points[0].text, 60)
    return base.one_liner


def _clock(ms: int | None) -> str:
    if ms is None:
        return "00:00"
    seconds = ms // 1000
    hours, rem = divmod(seconds, 3600)
    minutes, sec = divmod(rem, 60)
    return f"{hours:02d}:{minutes:02d}:{sec:02d}" if hours else f"{minutes:02d}:{sec:02d}"


def _label(ms: int | None) -> str:
    return f"[{_clock(ms)}]"
