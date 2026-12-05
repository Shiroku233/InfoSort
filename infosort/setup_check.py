"""首次使用准备检查：核心流程不依赖任何工具/模型；这里给出可选增强项的状态与指引。"""

from __future__ import annotations

from pathlib import Path

import httpx

from . import asr, external_ai
from .config import asr_dir, asr_model, ollama_url, t1_model
from .tools_check import status as tools_status

CHROME_PATHS = (
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
)


def _chrome() -> str:
    for path in CHROME_PATHS:
        if Path(path).exists():
            return path
    return ""


def _ollama() -> tuple[bool, str, list[str]]:
    try:
        response = httpx.get(f"{ollama_url()}/api/tags", timeout=1.5)
        response.raise_for_status()
        models = [item.get("name", "") for item in response.json().get("models", [])]
        wanted = t1_model()
        found = any(name == wanted or name.startswith(wanted + ":") for name in models)
        return True, f"已连接；模型 {wanted} {'已安装' if found else '未安装'}", models
    except Exception:  # noqa: BLE001
        return False, "没连上 Ollama（不装也能用抽取式初稿）", []


def status(db) -> dict:
    tools = tools_status()
    chrome = _chrome()
    model_ref = asr_model()
    model_ok = Path(model_ref).is_dir() or any(asr_dir().glob("*"))
    ollama_ok, ollama_detail, models = _ollama()
    ai_ok = external_ai.configured(db)

    items = [
        {
            "key": "chrome",
            "label": "Chrome 浏览器",
            "required": False,
            "ok": bool(chrome),
            "detail": chrome or "未在默认路径找到 Chrome（用其他浏览器也能导入）",
            "guide": "推荐 Chrome：BiliShelf / MarkDownload 插件在 Chrome 上最稳。",
        },
        {
            "key": "yt_dlp",
            "label": "yt-dlp（补文字 / 截画面）",
            "required": False,
            "ok": tools["yt_dlp"]["found"],
            "detail": tools["yt_dlp"]["version"] or "未安装",
            "guide": "winget install yt-dlp.yt-dlp    # 或 uv tool install yt-dlp",
        },
        {
            "key": "ffmpeg",
            "label": "ffmpeg / ffprobe（抽画面）",
            "required": False,
            "ok": tools["ffmpeg"]["found"] and tools["ffprobe"]["found"],
            "detail": tools["ffmpeg"]["version"] or "未安装",
            "guide": "winget install Gyan.FFmpeg    # ffprobe 会一起装",
        },
        {
            "key": "asr",
            "label": "语音转写（faster-whisper + 模型）",
            "required": False,
            "ok": asr.available() and model_ok,
            "detail": (
                "已就绪" if asr.available() and model_ok else
                ("已装 faster-whisper，模型未找到" if asr.available() else "未安装 faster-whisper")
            ),
            "guide": "uv sync --extra asr；uv run python scripts/download_whisper.py；或设置 INFOSORT_ASR_MODEL",
        },
        {
            "key": "ollama",
            "label": "本地模型 T1（可选）",
            "required": False,
            "ok": ollama_ok,
            "detail": ollama_detail,
            "guide": "装 Ollama 后 ollama pull qwen2.5:7b；不装会自动用抽取式 T0。",
        },
        {
            "key": "ai",
            "label": "AI 接口（精修 / 追问，可选）",
            "required": False,
            "ok": ai_ok,
            "detail": "已配置" if ai_ok else "未配置",
            "guide": "设置 → AI 接口：填 Base URL / 模型 / Key。",
        },
    ]
    return {
        "items": items,
        "missing": sum(1 for item in items if not item["ok"]),
        "core_ready": True,
        "note": "核心流程（导入 → 初稿 → 导出）不需要以上任何可选工具；它们只影响转写、画面、AI 精修。",
        "chrome_models": models,
    }
