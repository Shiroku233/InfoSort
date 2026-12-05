"""通用外部 AI 接口：OpenAI 兼容 /chat/completions，用户自选 base_url/model/key。"""

from __future__ import annotations

import os
from pathlib import Path

import httpx

_PROMPT_FILE = Path(__file__).resolve().parent / "prompts" / "refine.md"
_ARTICLE_PROMPT_FILE = Path(__file__).resolve().parent / "prompts" / "refine-article.md"


def _load_prompt(article: bool = False) -> str:
    path = _ARTICLE_PROMPT_FILE if article else _PROMPT_FILE
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return _FALLBACK_PROMPT


class ExternalAIError(Exception):
    pass


def api_key(db) -> str:
    return os.environ.get("INFOSORT_AI_API_KEY") or (db.get_setting("ai_api_key") or "")


def config(db) -> dict:
    raw = db.get_setting("ai_max_tokens", "0") or "0"
    try:
        max_tokens = max(0, min(int(raw), 32000))
    except ValueError:
        max_tokens = 0
    return {
        "base_url": db.get_setting("ai_base_url", ""),
        "model": db.get_setting("ai_model", ""),
        "max_tokens": max_tokens,
        "has_key": bool(api_key(db)),
    }


def configured(db) -> bool:
    return bool(db.get_setting("ai_base_url") and db.get_setting("ai_model") and api_key(db))


_FALLBACK_PROMPT = (
    "你是资深技术助教。请把下面的视频提纲和原文整理成一份可自学的教学笔记：\n"
    "按主题讲解，每个主题写清定义、为什么、怎么做、具体例子、常见误区；\n"
    "保留命令/数字/术语和 [mm:ss] 时间戳；修正明显 ASR 错词；\n"
    "不要编造原文没有的内容，不确定的地方标 ⚠️ 待确认；只输出 Markdown。"
)


def _endpoint(base_url: str) -> str:
    url = base_url.rstrip("/")
    if not url.endswith("/chat/completions"):
        url += "/chat/completions"
    return url


def chat_with_config(
    question: str,
    note_markdown: str,
    *,
    base_url: str,
    model: str,
    key: str,
    quote: str = "",
    history: list[dict] | None = None,
    timeout: float = 120.0,
    max_tokens: int = 0,
) -> str:
    if not base_url or not model or not key:
        raise ExternalAIError("AI 接口未配置：先在设置里填 base_url / model / Key")
    system = (
        "你是学习助教。只依据提供的笔记与原文回答，不要编造。"
        "回答用中文，先给结论，再分点解释；涉及操作时写具体命令/步骤；"
        "引用原文时保留 [mm:ss]；如果笔记没有说明，直接说“笔记未说明”，并建议回看的位置。"
    )
    context = [f"当前笔记：\n{note_markdown[:10000]}"]
    if quote.strip():
        context.append(f"用户选中的原文片段：\n{quote.strip()[:2000]}")
    conversation = ""
    for message in (history or [])[-12:]:
        role = "用户" if message.get("role") == "user" else "助教"
        conversation += f"\n{role}：{str(message.get('content', ''))[:2000]}"
    user = (
        "\n\n".join(context)
        + (f"\n\n对话历史：{conversation}" if conversation else "")
        + f"\n\n用户问题：{question[:2000]}"
    )
    content, _finish = _chat(
        _endpoint(base_url),
        [{"role": "system", "content": system}, {"role": "user", "content": user}],
        model,
        key,
        timeout,
        max_tokens,
    )
    return content


def expand(
    title: str,
    raw_markdown: str,
    transcript: str,
    *,
    base_url: str,
    model: str,
    key: str,
    platform: str = "",
    kind: str = "",
    timeout: float = 180.0,
    max_tokens: int = 0,
) -> str:
    if not base_url or not model or not key:
        raise ExternalAIError("外部 AI 未配置：需要 base_url、model 和 API Key")
    article = kind in {"article", "web"} or platform in {"zhihu", "xhs"}
    url = _endpoint(base_url)
    user = (
        f"标题：{title}\n\n"
        f"本地提纲：\n{raw_markdown[:12000]}\n\n"
        f"原文段落：\n{transcript[:12000]}"
    )
    messages: list[dict] = [
        {"role": "system", "content": _load_prompt(article)},
        {"role": "user", "content": user},
    ]
    parts: list[str] = []
    finish: str | None = None
    for _ in range(5):
        content, finish = _chat(url, messages, model, key, timeout, max_tokens)
        parts.append(content)
        if finish != "length":
            break
        messages += [
            {"role": "assistant", "content": content},
            {"role": "user", "content": "请从断点继续写完，不要重复已写内容。"},
        ]
    markdown = "\n".join(part for part in parts if part).strip()
    if finish == "length":
        markdown += (
            "\n\n> 注：输出达到 max_tokens 上限，可能仍未写完；"
            "请在设置里调大“最大输出 tokens”后重新润色。"
        )
    return markdown


def _chat(
    url: str,
    messages: list[dict],
    model: str,
    key: str,
    timeout: float,
    max_tokens: int,
) -> tuple[str, str | None]:
    payload = {
        "model": model,
        "messages": messages,
        "temperature": 0.4,
        "stream": False,
    }
    if max_tokens and max_tokens > 0:
        payload["max_tokens"] = max_tokens
    try:
        response = httpx.post(
            url,
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            json=payload,
            timeout=timeout,
        )
        response.raise_for_status()
        data = response.json()
    except httpx.HTTPStatusError as exc:
        detail = exc.response.text[:300]
        raise ExternalAIError(f"外部 AI 返回 {exc.response.status_code}：{detail}") from exc
    except Exception as exc:
        raise ExternalAIError(str(exc)) from exc

    try:
        choice = (data.get("choices") or [])[0] or {}
        message = choice.get("message") or {}
        content = message.get("content")
        if isinstance(content, list):
            content = "".join(
                str(part.get("text", "")) if isinstance(part, dict) else str(part)
                for part in content
            )
        if not isinstance(content, str) or not content.strip():
            content = message.get("reasoning_content") or data.get("output_text") or ""
        finish = choice.get("finish_reason")
    except (KeyError, IndexError, TypeError, AttributeError) as exc:
        raise ExternalAIError("外部 AI 返回格式不符合 OpenAI 兼容协议") from exc

    if not isinstance(content, str) or not content.strip():
        keys = ",".join(sorted(data.keys()))[:120]
        raise ExternalAIError(
            f"外部 AI 返回为空（finish_reason={finish or '未知'}，响应字段={keys}）。"
            "若使用推理模型，请把最大输出 tokens 调大，或换非推理模型"
        )
    return content.strip(), finish
