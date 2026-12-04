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
from .t0 import Point, Section, T0Result, Topic, summarize

MAX_POINTS = {"brief": 5, "standard": 6, "digest": 8}
CHUNK_CHARS = 8000
MAP_POINTS = 10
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

    # 短文优先单次「整篇提纲」：模型能看到完整上下文，覆盖度比 map-reduce 好
    if len(text) > 12000:
        try:
            outline = _call(build_outline_prompt(title, lines), model, timeout)
            final = _parse_reduce(outline, [], base)
            if final is not None:
                final = _assign_timestamps(final, lines)
                return AnalyzeOutcome(final, 1)
        except T1Unavailable:
            pass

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
    merged = _merge_points(points, 40)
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
                final = _add_missing(final, merged)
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
        "1. 只挑信息句：定义、事实、机制、步骤、对比、结论；忽略寒暄、口头禅、重复。\n"
        "2. 本段尽量多列：8–12 条，覆盖这一段里的所有具体信息（命令、数字、例子、注意事项）。\n"
        "3. 每条尽量保留原文措辞，只删语气词和重复；不要改写成“介绍了…”这类元叙述。\n"
        "4. 每条一句、≤110 字；保留数字和英文术语（Shell/bash/printf 等）。\n"
        "5. 时间戳只能从下面原文里选，不得编造。\n"
        "6. summary 用 2–3 句书面语概括这一段。\n"
        "6. 字幕可能有语音识别错误：按上下文纠正明显术语（如 美元Shell→$SHELL、附进程→父进程），"
        "但不要改变事实或编造内容。\n"
        f"标题：{title}\n"
        f"字幕：\n{body}\n"
        '只输出 JSON：{"summary": "...", "points": [{"text": "...", "t": "mm:ss"}]}'
    )


def build_outline_prompt(title: str, lines: list[tuple[int | None, str]]) -> str:
    body = "\n".join(
        f"[{_clock(ts)}] {text}" if ts is not None else text for ts, text in lines
    )
    return (
        "下面是一条视频的完整字幕（带时间戳）。请像做阅读理解题一样，按主题整理关键信息，"
        "目标是读者不用看原片也能掌握内容。\n"
        "输出 JSON：\n"
        '{"thesis":"一句话主旨（≤60字）",'
        '"background":"2-3句：视频要解决什么问题/前提",'
        '"topics":[{"title":"主题名（用原文概念）",'
        '"intro":"可选：1句导语",'
        '"points":[{"text":"关键信息句","t":"mm:ss"}]}],'
        '"terms":[{"term":"术语","meaning":"原文给出的大白话解释"}],'
        '"caveats":["前提/反例/风险"]}\n'
        "要求：\n"
        "- topics 5–10 个，按视频顺序排列，覆盖开头引入（历史/比喻/问题动机）、中间机制、结尾结论；"
        "每个主题对应原文的一段连续内容，标题用原文概念；\n"
        "- 每个 topic 6–12 条 points；**不要只挑“最重要的几条”**，原文里的定义、机制、命令、数字、"
        "类比、例子、注意事项都要保留；不要合并不同信息；\n"
        "- 每条 1–2 句（≤160字），尽量保留原文措辞，只删口头禅、语气词和重复；"
        "不要改写成“介绍了…”这类元叙述；\n"
        "- t 必须从字幕里选（写成 mm:ss），没有把握就不要输出该条；同一信息只出现一次；\n"
        "- terms 只收原文解释过的词；caveats 写原文明确提到的限制。\n"
        f"标题：{title}\n"
        f"字幕：\n{body}"
    )


def build_reduce_prompt(title: str, summaries: list[str], points: list[Point]) -> str:
    summary_text = "\n".join(f"- {summary}" for summary in summaries) or "（无）"
    point_text = "\n".join(f"[{point.ts or '[??:??]'}] {point.text}" for point in points)
    return (
        "你在整理一条视频的提纲式学习笔记。目标：像做阅读理解题一样，**用原文组织关键信息**，"
        "不要改写成抽象总结。\n"
        "输入是分块概括和带时间戳的候选信息句。\n"
        "输出 JSON：\n"
        '{"thesis":"一句话主旨（≤60字）",'
        '"background":"2-3句：视频要解决什么问题/前提",'
        '"topics":[{"title":"主题名（用原文概念）",'
        '"intro":"可选：1句导语，说明这一段在讲什么",'
        '"points":[{"text":"关键信息句","t":"mm:ss"}]}],'
        '"terms":[{"term":"术语","meaning":"原文给出的大白话解释"}],'
        '"caveats":["前提/反例/风险"]}\n'
        "要求：\n"
        "- topics 5–10 个，按视频顺序排列；标题用原文概念（如“终端的历史”“Shell”）；\n"
        "- 每个 topic 4–10 条 points；**不要丢弃候选细节**：定义、机制、命令、数字、类比、例子、"
        "注意事项都要归入某个主题；\n"
        "- 每条 1–2 句（≤160字），尽量保留原文措辞，只删口头禅、语气词和重复；"
        "不要改写成“介绍了…”这类元叙述，也不要编造原文没有的内容；\n"
        "- points 的 t 只能从候选时间戳里选；同一个信息只出现一次；\n"
        "- intro 只写能帮助理解的一句过渡，没有就留空；\n"
        "- terms 只收原文确实解释过的词，meaning 用原文意思，不要用术语解释术语。\n"
        f"标题：{title}\n"
        f"分块概括：\n{summary_text}\n"
        f"候选信息句：\n{point_text}"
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
        if not point_text:
            continue
        # 原文句子可能较长：截断而不是丢弃，避免整段内容消失
        points.append({"text": truncate(point_text, 160), "ts_ms": _parse_ts(raw_point.get("t"))})
    return {"summary": str(parsed.get("summary") or "").strip(), "points": points}


def _parse_reduce(data: dict, merged: list[Point], base: T0Result) -> T0Result | None:
    parsed = _json_payload(data)
    thesis = str(parsed.get("thesis") or parsed.get("one_liner") or "").strip()
    background = str(parsed.get("background") or "").strip()
    topics: list[Topic] = []
    seen: list[str] = []
    raw_topics = parsed.get("topics") or []
    if isinstance(raw_topics, list):
        for item in raw_topics[:8]:
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "").strip()
            intro = str(item.get("intro") or "").strip()
            points: list[Point] = []
            for raw_point in item.get("points", [])[:10]:
                if isinstance(raw_point, str):
                    raw_point = {"text": raw_point}
                if not isinstance(raw_point, dict):
                    continue
                text = str(raw_point.get("text") or "").strip()
                if not text:
                    continue
                text = truncate(text, 200)
                if any(_similar(text, kept, threshold=0.92) for kept in seen):
                    continue
                ts_ms = _parse_ts(raw_point.get("t"))
                if ts_ms is None:
                    ts_ms = _match_ts(text, merged)
                seen.append(text)
                points.append(
                    Point(
                        text=text,
                        ts=f"[{_clock(ts_ms)}]" if ts_ms is not None else "",
                        ts_ms=ts_ms,
                    )
                )
            if title and points:
                topics.append(Topic(title=title, points=points, intro=intro))
    if not thesis or not topics:
        return None
    all_points = [point for topic in topics for point in topic.points]
    caveats = [str(item).strip() for item in parsed.get("caveats", []) if str(item).strip()][:3]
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
        topics=topics,
        steps=[],
        sections=[],
        points=all_points,
        limitations=caveats,
        terms=terms[:12],
        strength=3.6,
    )


def _assign_timestamps(result: T0Result, lines: list[tuple[int | None, str]]) -> T0Result:
    """模型没给时间戳时，用原文相似度把每条要点映射回字幕时间点。"""
    candidates = [(ts, text) for ts, text in lines if ts is not None]
    if not candidates or not result.topics:
        return result
    for topic in result.topics:
        for point in topic.points:
            if point.ts_ms is not None:
                continue
            best_ts = None
            best_score = 0.0
            for ts, text in candidates:
                score = _overlap(point.text, text)
                if score > best_score:
                    best_score, best_ts = score, ts
            if best_ts is not None and best_score >= 0.45:
                point.ts_ms = best_ts
                point.ts = f"[{_clock(best_ts)}]"
    return result


def _overlap(a: str, b: str) -> float:
    sa, sb = set(_PUNCT.sub("", a)), set(_PUNCT.sub("", b))
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / min(len(sa), len(sb))


def _add_missing(result: T0Result, merged: list[Point]) -> T0Result:
    """模型归纳时容易漏掉细节：把没被覆盖的候选句按时间并入最接近的主题。"""
    if not result.topics:
        return result
    covered = [point.text for topic in result.topics for point in topic.points]
    missing: list[Point] = []
    for point in merged:
        if any(_similar(point.text, text, threshold=0.75) for text in covered):
            continue
        if any(_similar(point.text, kept.text, threshold=0.85) for kept in missing):
            continue
        missing.append(point)
    if not missing:
        return result

    topics = list(result.topics)
    for point in missing:
        if point.ts_ms is None:
            topics.append(Topic(title="补充信息", points=[point], intro=""))
            continue
        best_index = 0
        best_distance = float("inf")
        for index, topic in enumerate(topics):
            stamps = [p.ts_ms for p in topic.points if p.ts_ms is not None]
            if not stamps:
                continue
            low, high = min(stamps), max(stamps)
            distance = 0 if low <= point.ts_ms <= high else min(
                abs(point.ts_ms - low), abs(point.ts_ms - high)
            )
            if distance < best_distance:
                best_distance, best_index = distance, index
        topics[best_index].points.append(point)

    for topic in topics:
        topic.points.sort(key=lambda item: (item.ts_ms is None, item.ts_ms or 0))
    topics = [topic for topic in topics if topic.points]
    all_points = [point for topic in topics for point in topic.points]
    return replace(result, topics=topics, points=all_points)


def _ensure_depth(result: T0Result, map_sections: list[Section], merged: list[Point]) -> T0Result:
    """模型偶尔只给 1 个步骤/2 条事实：用分块概括和地图要点补齐，保证可学。"""
    if result.topics:
        return result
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
