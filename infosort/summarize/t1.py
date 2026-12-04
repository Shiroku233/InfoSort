"""T1 本地小模型（Ollama）：只改写 T0 已有要点，不新增事实；失败一律降级 T0。

调用约束（docs/04 §3.3、docs/09 §3）：只连本机 127.0.0.1；单条 ≤4 次调用；
超时/不可用/输出不合法 → 抛 T1Unavailable，由调用方退回 T0。
"""

from __future__ import annotations

import json
from dataclasses import replace

import httpx

from ..config import ollama_url, t1_model
from .t0 import Point, T0Result

MAX_POINTS = 7
MAX_POINT_CHARS = 120


class T1Unavailable(Exception):
    """Ollama 不可用、超时或输出不合法；调用方应降级 T0。"""


def available(timeout: float = 1.0) -> bool:
    """探活：GET /api/tags，1 秒超时，失败即视为不可用（不阻塞主流程）。"""
    try:
        response = httpx.get(f"{ollama_url()}/api/tags", timeout=timeout)
        return response.status_code == 200
    except Exception:  # noqa: BLE001 - 任何连接问题都按不可用处理
        return False


def rewrite(
    result: T0Result,
    title: str,
    style: str,
    *,
    model: str | None = None,
    timeout: float = 120.0,
) -> T0Result:
    """用本地模型改写 one_liner/points/limitations/keywords，时间戳沿用 T0 的原句。"""
    if not result.points:
        raise T1Unavailable("没有可改写的要点（信息不足）")
    model = model or t1_model()
    prompt = build_prompt(result, title, style)
    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "format": "json",
        "options": {"temperature": 0.2},
    }
    try:
        response = httpx.post(f"{ollama_url()}/api/generate", json=payload, timeout=timeout)
        response.raise_for_status()
        data = response.json()
    except Exception as exc:
        raise T1Unavailable(str(exc)) from exc
    return _apply(_parse(data.get("response", "")), result)


def build_prompt(result: T0Result, title: str, style: str) -> str:
    points = "\n".join(f"[{index}] {point.text}" for index, point in enumerate(result.points))
    limitations = "；".join(result.limitations) or "无"
    style_rule = {
        "brief": "brief：一句话结论 ≤60 字，3–5 条要点，每条 ≤40 字。",
        "standard": "standard：一句话结论 ≤60 字，3–7 条要点，每条 ≤90 字。",
    }.get(style, "保持简洁。")
    return (
        "你在改写一份中文内容摘要，只能使用下面「候选要点」里的事实。\n"
        "规则：不得添加原文没有的事实；不得编造链接或数字；保留专有名词；不要写“本文介绍了”“希望对你有帮助”。\n"
        f"风格：{style_rule}\n"
        f"标题：{title}\n"
        f"一句话结论：{result.one_liner}\n"
        f"候选要点：\n{points}\n"
        f"已知局限：{limitations}\n"
        '只输出 JSON，格式：{"one_liner": "...", "points": [{"i": 0, "text": "..."}], '
        '"limitations": ["..."], "keywords": ["..."]}'
    )


def _parse(raw: str) -> dict:
    text = (raw or "").strip()
    if text.startswith("```"):
        lines = [line for line in text.splitlines() if not line.strip().startswith("```")]
        text = "\n".join(lines)
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise T1Unavailable(f"模型输出不是合法 JSON：{exc}") from exc
    if not isinstance(data, dict):
        raise T1Unavailable("模型输出不是 JSON 对象")
    return data


def _apply(data: dict, result: T0Result) -> T0Result:
    one_liner = str(data.get("one_liner") or "").strip()
    if not one_liner:
        raise T1Unavailable("缺少 one_liner")

    raw_points = data.get("points")
    if not isinstance(raw_points, list) or not raw_points:
        raise T1Unavailable("缺少 points")
    points: list[Point] = []
    for raw in raw_points[:MAX_POINTS]:
        if not isinstance(raw, dict):
            continue
        try:
            index = int(raw.get("i", -1))
        except (TypeError, ValueError):
            continue
        text = str(raw.get("text") or "").strip()
        if not 0 <= index < len(result.points) or not text or len(text) > MAX_POINT_CHARS:
            continue
        source = result.points[index]
        points.append(Point(text=text, ts=source.ts, ts_ms=source.ts_ms, score=source.score))
    if not points:
        raise T1Unavailable("points 全部不合法")

    limitations = [
        str(item).strip() for item in data.get("limitations", []) if str(item).strip()
    ][:3]
    keywords = [
        str(item).strip() for item in data.get("keywords", []) if str(item).strip()
    ][:5]
    return replace(
        result,
        one_liner=one_liner,
        points=points,
        limitations=limitations or result.limitations,
        keywords=keywords or result.keywords,
    )
