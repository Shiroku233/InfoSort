"""T1 本地模型（Ollama）：把字幕/正文提炼成「知识笔记」（map-reduce）。

约束（docs/04 §3.3、docs/09 §3）：只连本机；单条 ≤4 次调用；超时/不可用/输出不合法
一律抛 T1Unavailable，由调用方降级 T0。时间戳只能来自输入字幕，模型不得编造。

流程：字幕 → 分块 map（每块概括 + 要点）→ reduce（整篇结构 + 关键要点）→ T0Result。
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

MAX_POINTS = {"brief": 5, "standard": 6, "digest": 8}
CHUNK_CHARS = 8000
MAP_POINTS = 6
NUM_CTX = 16384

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
    """字幕 → 分块提炼 → 整篇合并；总调用次数 ≤ max_calls。"""
    text = (text or "").strip()
    if not text:
        raise T1Unavailable("没有可提炼的文本")
    model = model or t1_model()
    base = summarize(title, text, segments, style)  # T0 提供原话/局限/关键词
    lines = _timestamped_lines(text, segments)
    chunks = _chunk_lines(lines, max(1, max_calls - 1))
    points: list[dict] = []
    summaries: list[str] = []
    map_sections: list[Section] = []
    for index, chunk in enumerate(chunks):
        prompt = build_map_prompt(title, chunk["lines"], index + 1, len(chunks))
        parsed = _parse_map(_call(prompt, model, timeout))
        points.extend(parsed["points"])
        if parsed["summary"]:
            summaries.append(parsed["summary"])
            map_sections.append(
                Section(
                    label=_label(chunk["start_ms"]),
                    text=truncate(parsed["summary"], 220),
                    ts=_label(chunk["start_ms"]),
                )
            )
    merged = _merge_points(points, 10)
    calls = len(chunks)
    if not merged:
        raise T1Unavailable("模型没有产出可用要点")

    # 有预算时再做一次 reduce：整篇结构 + 精选要点；失败则退回 map 结果
    if max_calls > calls:
        try:
            reduced = _call(build_reduce_prompt(title, summaries, merged), model, timeout)
            calls += 1
            final = _parse_reduce(reduced, merged, base)
            if final is not None:
                return AnalyzeOutcome(_ensure_depth(final, map_sections, merged), calls)
        except T1Unavailable:
            pass

    one_liner = _one_liner(map_sections, merged, base)
    return AnalyzeOutcome(
        result=replace(
            base,
            one_liner=one_liner,
            background=base.one_liner,
            steps=map_sections,
            sections=map_sections or base.sections,
            points=merged,
            actions=[],
            terms=[],
            strength=3.0,
        ),
        calls=calls,
    )


# -- prompts ---------------------------------------------------------------
def build_map_prompt(title: str, lines: list[str], index: int, total: int) -> str:
    body = "\n".join(lines)
    return (
        "你在为一条中文技术视频写学习笔记。下面是带时间戳的字幕片段"
        f"（第 {index}/{total} 段）。\n"
        "要求：\n"
        "1. 只提取知识性内容：概念、机制、步骤、对比、结论；忽略寒暄、口头禅、重复。\n"
        "2. 每条要点必须是完整的一句话（说明“是什么/为什么/怎么做”），不能只是名词短语。\n"
        "3. 每条 ≤80 字；保留数字和英文术语（Shell/bash/printf 等）。\n"
        "4. 时间戳只能从下面原文里选，不得编造。\n"
        "5. summary 用 2–4 句书面语概括这一段。\n"
        "6. 字幕可能有语音识别错误：按上下文纠正明显术语（如 美元Shell→$SHELL、附进程→父进程），"
        "但不要改变事实或编造内容。\n"
        f"标题：{title}\n"
        f"字幕：\n{body}\n"
        '只输出 JSON：{"summary": "...", "points": [{"text": "...", "t": "mm:ss"}]}'
    )


def build_reduce_prompt(title: str, summaries: list[str], points: list[Point]) -> str:
    summary_text = "\n".join(f"- {summary}" for summary in summaries) or "（无）"
    point_text = "\n".join(f"[{point.ts or '[??:??]'}] {point.text}" for point in points)
    return (
        "你在整理一条视频的学习笔记。目标：读者读完能复述视频的逻辑链、知道怎么用，"
        "不必再看原片；信息密度优先，不要空话。\n"
        "输入是各段概括和带时间戳的候选要点。\n"
        "输出 JSON，字段如下：\n"
        '{"thesis":"一句主旨：对象+关键结论（≤60字）",'
        '"background":"2-3句：视频要解决什么问题、前提、为什么值得看",'
        '"steps":[{"title":"环节名","body":"3-5句：定义/机制/为什么这样做/例子或对比","t":"mm:ss"}],'
        '"facts":[{"text":"定义/数字/对比/结论","t":"mm:ss"}],'
        '"actions":["可以直接照做的具体动作"],'
        '"caveats":["前提、反例、风险"],'
        '"terms":[{"term":"英文术语","meaning":"中文解释"}]}\n'
        "要求：\n"
        "- steps 3–6 个，按时间先后排列，每一步讲不同方面；body 必须让零基础能照做："
        "先一句“这一步做什么”，再写“具体怎么做（命令/工具/界面/参数）”，最后一句“注意什么”；t 必填（mm:ss）；\n"
        "- facts 5–8 条，写清“是什么/多少/和什么对比”；术语首次出现时用一句大白话解释；\n"
        "- actions 3–6 条，必须具体到命令、工具名或点击位置，不能写“了解/掌握某某概念”；\n"
        "- terms 0–12 条，用大白话解释（≤40字），禁止用术语解释术语；\n"
        "- 信息密度优先：宁可多写一句机制解释，也不要写空话；\n"
        "- t 只能从候选要点里选，不得编造。\n"
        f"标题：{title}\n"
        f"分块概括：\n{summary_text}\n"
        f"候选要点：\n{point_text}"
    )


def build_prompt(result: T0Result, title: str, style: str) -> str:  # 兼容旧接口
    points = "\n".join(f"[{index}] {point.text}" for index, point in enumerate(result.points))
    return f"标题：{title}\n一句话：{result.one_liner}\n要点：\n{points}\n风格：{style}"


# -- Ollama ----------------------------------------------------------------
def _call(prompt: str, model: str, timeout: float) -> dict:
    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "format": "json",
        "options": {"temperature": 0.2, "num_ctx": NUM_CTX},
    }
    try:
        response = httpx.post(f"{ollama_url()}/api/generate", json=payload, timeout=timeout)
        response.raise_for_status()
        return response.json()
    except Exception as exc:
        raise T1Unavailable(str(exc)) from exc


def _json_payload(data: dict) -> dict:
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
    return parsed


def _parse_map(data: dict) -> dict:
    parsed = _json_payload(data)
    points: list[dict] = []
    for raw_point in parsed.get("points", [])[:MAP_POINTS]:
        if isinstance(raw_point, str):
            raw_point = {"text": raw_point}
        if not isinstance(raw_point, dict):
            continue
        point_text = str(raw_point.get("text") or "").strip()
        if not point_text or len(point_text) > 120:
            continue
        points.append({"text": point_text, "ts_ms": _parse_ts(raw_point.get("t"))})
    return {"summary": str(parsed.get("summary") or "").strip(), "points": points}


def _parse_reduce(data: dict, merged: list[Point], base: T0Result) -> T0Result | None:
    parsed = _json_payload(data)
    thesis = str(parsed.get("thesis") or parsed.get("one_liner") or "").strip()
    background = str(parsed.get("background") or "").strip()
    raw_steps = parsed.get("steps") or parsed.get("sections")
    steps: list[Section] = []
    if isinstance(raw_steps, list):
        for item in raw_steps[:6]:
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "").strip()
            body = str(item.get("body") or "").strip()
            if title and body:
                ts_ms = _parse_ts(item.get("t"))
                steps.append(
                    Section(
                        label=title,
                        text=truncate(body, 320),
                        ts=f"[{_clock(ts_ms)}]" if ts_ms is not None else "",
                        ts_ms=ts_ms,
                    )
                )
    raw_points = parsed.get("facts") or parsed.get("points")
    facts: list[Point] = []
    if isinstance(raw_points, list):
        for item in raw_points[:8]:
            if isinstance(item, str):
                item = {"text": item}
            if not isinstance(item, dict):
                continue
            text = str(item.get("text") or "").strip()
            if not text or len(text) > 140:
                continue
            ts_ms = _parse_ts(item.get("t"))
            if ts_ms is None:
                ts_ms = _match_ts(text, merged)
            facts.append(
                Point(
                    text=text,
                    ts=f"[{_clock(ts_ms)}]" if ts_ms is not None else "",
                    ts_ms=ts_ms,
                )
            )
    if not thesis or not steps:
        return None
    steps.sort(key=lambda step: (step.ts_ms is None, step.ts_ms or 0))
    unique_steps: list[Section] = []
    for step in steps:
        if any(_similar(step.text, kept.text, threshold=0.92) for kept in unique_steps):
            continue
        unique_steps.append(step)
    steps = unique_steps
    step_texts = [step.text for step in steps]
    unique_facts: list[Point] = []
    for fact in facts:
        if any(_similar(fact.text, kept.text, threshold=0.9) for kept in unique_facts):
            continue
        unique_facts.append(fact)
    facts = unique_facts
    facts.sort(key=lambda fact: (fact.ts_ms is None, fact.ts_ms or 0))
    raw_actions = [str(item).strip() for item in parsed.get("actions", []) if str(item).strip()]
    actions = [
        action
        for action in raw_actions
        if len(action) >= 6 and not _too_similar(action, step_texts)
    ][:4]
    raw_caveats = [str(item).strip() for item in parsed.get("caveats", []) if str(item).strip()]
    caveats = [
        item for item in raw_caveats
        if any(key in item for key in ("局限", "风险", "不足", "前提", "无法", "不能", "不适用"))
    ][:3]
    if not caveats:
        caveats = ["视频没有明确说明适用边界或局限。"]
    terms: list[tuple[str, str]] = []
    for item in parsed.get("terms", []):
        if isinstance(item, dict):
            term = str(item.get("term") or "").strip()
            meaning = str(item.get("meaning") or "").strip()
            if term and meaning:
                terms.append((term, meaning))
    return replace(
        base,
        one_liner=thesis,
        background=background or base.one_liner,
        steps=steps,
        sections=steps,
        points=facts or merged,
        actions=actions,
        terms=terms[:8],
        limitations=caveats,
        strength=3.5,
    )


def _ensure_depth(result: T0Result, map_sections: list[Section], merged: list[Point]) -> T0Result:
    """模型偶尔只给 1 个步骤/2 条事实：用分块概括和地图要点补齐，保证可学。"""
    steps = list(result.steps)
    for section in map_sections:
        if len(steps) >= 4:
            break
        if any(_PUNCT.sub("", section.text) == _PUNCT.sub("", kept.text) for kept in steps):
            continue
        steps.append(
            Section(
                label=section.ts or "分块要点",
                text=section.text,
                ts=section.ts,
                ts_ms=section.ts_ms,
            )
        )
    facts = list(result.points)
    for point in merged:
        if len(facts) >= 6:
            break
        if any(_PUNCT.sub("", point.text) == _PUNCT.sub("", kept.text) for kept in facts):
            continue
        facts.append(point)
    steps.sort(key=lambda step: (step.ts_ms is None, step.ts_ms or 0))
    facts.sort(key=lambda fact: (fact.ts_ms is None, fact.ts_ms or 0))
    return replace(result, steps=steps, sections=steps, points=facts)


def _too_similar(text: str, others: list[str]) -> bool:
    for other in others:
        if _similar(text, other):
            return True
        if len(text) >= 8 and (text in other or other in text):
            return True
    return False


def _match_ts(text: str, candidates: list[Point]) -> int | None:
    for point in candidates:
        if point.ts_ms is not None and (_similar(text, point.text) or point.text in text):
            return point.ts_ms
    return None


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


def _chunk_lines(lines: list[tuple[int | None, str]], map_budget: int) -> list[dict]:
    total = sum(len(line) + 1 for _, line in lines)
    if total == 0:
        raise T1Unavailable("没有可提炼的文本")
    calls = max(1, min(map_budget, 3))
    size = min(CHUNK_CHARS, max(1500, -(-total // calls)))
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


def _merge_points(points: list[dict], limit: int) -> list[Point]:
    merged: list[Point] = []
    seen: set[str] = set()
    for item in points:
        text = item["text"]
        key = _PUNCT.sub("", text)
        if not key or key in seen:
            continue
        if any(_similar(text, point.text) for point in merged):
            continue
        seen.add(key)
        ts_ms = item.get("ts_ms")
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


def _similar(a: str, b: str, threshold: float = 0.8) -> bool:
    sa, sb = set(_PUNCT.sub("", a)), set(_PUNCT.sub("", b))
    if not sa or not sb:
        return False
    return len(sa & sb) / len(sa | sb) > threshold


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
