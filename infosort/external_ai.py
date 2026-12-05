"""通用外部 AI 接口：OpenAI 兼容 /chat/completions，用户自选 base_url/model/key。"""

from __future__ import annotations

import os

import httpx


class ExternalAIError(Exception):
    pass


def api_key(db) -> str:
    return os.environ.get("INFOSORT_AI_API_KEY") or (db.get_setting("ai_api_key") or "")


def config(db) -> dict:
    return {
        "base_url": db.get_setting("ai_base_url", ""),
        "model": db.get_setting("ai_model", ""),
        "has_key": bool(api_key(db)),
    }


def configured(db) -> bool:
    return bool(db.get_setting("ai_base_url") and db.get_setting("ai_model") and api_key(db))


SYSTEM_PROMPT = (
    "你是资深技术编辑。下面是一条视频的本地提纲和原文（可能有语音识别错误）。"
    "请重写成一份教学笔记，读者是零基础：\n"
    "1) 先用 2-3 句说明这条视频解决什么问题；\n"
    "2) 按主题讲解，每个主题补上：为什么、怎么做、一个具体例子、一个常见误区；\n"
    "3) 保留原文中的命令、数字、术语，并修正明显 ASR 错误；\n"
    "4) 关键处保留 [mm:ss] 时间戳；\n"
    "5) 不要编造原文没有的事实；不确定的地方标注“原文未说明”。\n"
    "只输出 Markdown 正文，不要输出 JSON 或解释。"
)


def expand(
    title: str,
    raw_markdown: str,
    transcript: str,
    *,
    base_url: str,
    model: str,
    key: str,
    timeout: float = 180.0,
    max_tokens: int = 3000,
) -> str:
    if not base_url or not model or not key:
        raise ExternalAIError("外部 AI 未配置：需要 base_url、model 和 API Key")
    url = base_url.rstrip("/") + "/chat/completions"
    user = (
        f"标题：{title}\n\n"
        f"本地提纲：\n{raw_markdown[:12000]}\n\n"
        f"原文段落：\n{transcript[:12000]}"
    )
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user},
        ],
        "temperature": 0.4,
        "max_tokens": max_tokens,
        "stream": False,
    }
    try:
        response = httpx.post(
            url,
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            json=payload,
            timeout=timeout,
        )
        response.raise_for_status()
        data = response.json()
        content = data["choices"][0]["message"]["content"]
    except httpx.HTTPStatusError as exc:
        detail = exc.response.text[:300]
        raise ExternalAIError(f"外部 AI 返回 {exc.response.status_code}：{detail}") from exc
    except (KeyError, IndexError, TypeError) as exc:
        raise ExternalAIError("外部 AI 返回格式不符合 OpenAI 兼容协议") from exc
    except Exception as exc:
        raise ExternalAIError(str(exc)) from exc
    if not isinstance(content, str) or not content.strip():
        raise ExternalAIError("外部 AI 返回为空")
    return content.strip()
