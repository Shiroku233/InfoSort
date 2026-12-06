"""ASR（可选）：本地 faster-whisper 把音频/视频转成带时间戳字幕。

默认关闭；只有显式运行 `infosort asr` 或脚本才会调用。不联网（模型下载除外），
不登录平台；音频临时文件由调用方负责清理。
"""

from __future__ import annotations

import os
import re
import shutil
from pathlib import Path
from typing import Any

from .config import asr_dir, asr_model
from .log import get_logger
from .subtitles import Segment

logger = get_logger()

# 常见技术词：自动拼进 ASR 提示词，减少“美元Shell/binCSH”这类错误
_DEV_GLOSSARY = (
    "Shell",
    "bash",
    "zsh",
    "fish",
    "printf",
    "printenv",
    "export",
    "PPID",
    "PID",
    "DLL",
    "API",
    "SDK",
    "Git",
    "Linux",
    "Windows",
    "内核",
    "进程",
    "环境变量",
    "标准输入",
    "标准输出",
    "管道",
    "权限",
    "编译",
    "链接",
)
_ASCII_TERM = re.compile(r"[A-Za-z][A-Za-z0-9.+#_-]{1,20}")


def build_initial_prompt(title: str = "", extra: str = "") -> str:
    """从标题/简介里抽英文术语 + 内置词表，生成 ASR 提示词（无需用户输入）。"""
    terms: list[str] = []
    for token in _ASCII_TERM.findall(f"{title} {extra}"):
        if token.lower() not in {t.lower() for t in terms}:
            terms.append(token)
    glossary = "、".join(list(dict.fromkeys(terms + list(_DEV_GLOSSARY)))[:40])
    return (
        "以下是中文技术讲解，可能涉及这些术语："
        f"{glossary}。请用简体中文转写，英文术语保留原文，不要翻译，也不要省略数字。"
    )


class AsrUnavailable(Exception):
    """faster-whisper 未安装或模型不可用。"""


_model_cache: dict[str, Any] = {}


def available() -> bool:
    try:
        import faster_whisper  # noqa: F401
    except Exception:
        logger.debug("faster-whisper 未安装", exc_info=True)
        return False
    return True


def _device() -> tuple[str, str]:
    choice = os.environ.get("INFOSORT_ASR_DEVICE", "auto").lower()
    if choice == "cpu":
        return "cpu", "int8"
    if choice == "cuda":
        return "cuda", "float16"
    try:
        import ctranslate2

        if ctranslate2.get_cuda_device_count() > 0:
            return "cuda", "float16"
    except Exception:
        logger.debug("ctranslate2 CUDA 探测失败", exc_info=True)
    return "cpu", "int8"


def _cuda_dll_dirs() -> list[Path]:
    """ctranslate2 需要 cublas/cudnn 的 DLL；从环境变量、nvidia 包和 Ollama 安装目录找。"""
    candidates: list[Path] = []
    env = os.environ.get("INFOSORT_CUDA_DIR")
    if env:
        candidates.append(Path(env))
    try:
        import site

        for root in site.getsitepackages():
            candidates.extend((Path(root) / "nvidia").glob("*/bin"))
    except Exception:
        logger.debug("枚举 CUDA DLL 目录失败", exc_info=True)

    bases: list[Path] = []
    ollama = shutil.which("ollama")
    if ollama:
        bases.append(Path(ollama).resolve().parent / "lib" / "ollama")
    local = os.environ.get("LOCALAPPDATA")
    if local:
        bases.append(Path(local) / "Programs" / "Ollama" / "lib" / "ollama")
    for base in bases:
        for version in ("cuda_v12", "cuda_v13"):
            candidates.append(base / version)

    dirs: list[Path] = []
    seen: set[Path] = set()
    for path in candidates:
        resolved = path.resolve()
        if resolved in seen or not path.is_dir():
            continue
        seen.add(resolved)
        dirs.append(path)
    return dirs


def _prepare_cuda_dlls() -> None:
    dirs = _cuda_dll_dirs()
    if not dirs:
        return
    os.environ["PATH"] = ";".join(str(path) for path in dirs) + ";" + os.environ.get("PATH", "")
    for path in dirs:
        try:
            os.add_dll_directory(str(path))
        except (AttributeError, OSError):
            pass


def _load(model_size: str, download_root: Path) -> Any:
    local = Path(model_size)
    if local.is_dir():
        key = f"local:{local}"
    else:
        key = f"{model_size}|{download_root}"
    if key in _model_cache:
        return _model_cache[key]
    from faster_whisper import WhisperModel

    device, compute_type = _device()
    if device == "cuda":
        _prepare_cuda_dlls()
    try:
        model = WhisperModel(
            str(local) if local.is_dir() else model_size,
            device=device,
            compute_type=compute_type,
            download_root=None if local.is_dir() else str(download_root),
        )
    except Exception as exc:  # noqa: BLE001 - CUDA 不可用时退回 CPU
        logger.warning("CUDA 模型加载失败，回退 CPU（会明显变慢）：%s", exc)
        model = WhisperModel(
            str(local) if local.is_dir() else model_size,
            device="cpu",
            compute_type="int8",
            download_root=None if local.is_dir() else str(download_root),
        )
    _model_cache[key] = model
    return model


def _decode_audio(path: Path, sample_rate: int = 16_000):
    """自己用 PyAV 解码成 16k 单声道 float32，避免 faster-whisper 与 av 版本耦合。"""
    import av
    import numpy as np

    chunks = []
    with av.open(str(path)) as container:
        if not container.streams.audio:
            raise AsrUnavailable(f"没有音频轨：{path}")
        stream = container.streams.audio[0]
        resampler = av.AudioResampler(format="s16", layout="mono", rate=sample_rate)
        for frame in container.decode(stream):
            for resampled in resampler.resample(frame):
                chunks.append(resampled.to_ndarray().reshape(-1))
    if not chunks:
        raise AsrUnavailable(f"解码不出音频：{path}")
    return np.concatenate(chunks).astype("float32") / 32768.0


def _load_cpu(model_size: str, download_root: Path) -> Any:
    key = f"cpu|{model_size}|{download_root}"
    if key in _model_cache:
        return _model_cache[key]
    from faster_whisper import WhisperModel

    local = Path(model_size)
    model = WhisperModel(
        str(local) if local.is_dir() else model_size,
        device="cpu",
        compute_type="int8",
        download_root=None if local.is_dir() else str(download_root),
    )
    _model_cache[key] = model
    return model


def _is_cuda_error(exc: Exception) -> bool:
    text = str(exc).lower()
    return any(token in text for token in ("cublas", "cudnn", "cuda", "gpu"))


def _vad_asset_available() -> bool:
    try:
        import faster_whisper

        assets = Path(faster_whisper.__file__).parent / "assets"
        return any(assets.glob("silero_vad*.onnx"))
    except Exception:  # noqa: BLE001
        return False


def transcribe(
    media: str | Path,
    *,
    model_size: str | None = None,
    language: str = "zh",
    download_root: str | Path | None = None,
    vad_filter: bool = True,
    initial_prompt: str | None = None,
) -> list[Segment]:
    """音频/视频 → 带毫秒时间戳的分段；失败抛 AsrUnavailable。"""
    if not available():
        raise AsrUnavailable("faster-whisper 未安装：uv sync --extra asr")
    path = Path(media)
    if not path.exists():
        raise AsrUnavailable(f"文件不存在：{path}")
    model = _load(model_size or asr_model(), Path(download_root) if download_root else asr_dir())
    audio = _decode_audio(path)
    use_vad = vad_filter and _vad_asset_available()
    if vad_filter and not use_vad:
        logger.warning("VAD 模型未打包/缺失，本次关闭 vad_filter 继续转写")

    def run(active_model: Any) -> list[Segment]:
        if initial_prompt:
            prompt = initial_prompt
        elif (language or "").startswith("zh"):
            prompt = os.environ.get("INFOSORT_ASR_PROMPT") or build_initial_prompt()
        else:
            prompt = None
        segments, _info = active_model.transcribe(
            audio,
            language=language or None,
            vad_filter=use_vad,
            beam_size=5,
            initial_prompt=prompt,
        )
        collected: list[Segment] = []
        for segment in segments:  # 生成器在迭代时才真正跑模型
            text = (segment.text or "").strip()
            if text:
                collected.append(
                    Segment(
                        start_ms=int(float(segment.start) * 1000),
                        end_ms=int(float(segment.end) * 1000),
                        text=text,
                    )
                )
        return collected

    try:
        return run(model)
    except Exception as exc:
        if not _is_cuda_error(exc):
            raise AsrUnavailable(str(exc)) from exc
        logger.warning("CUDA 推理失败，回退 CPU（会明显变慢）：%s", exc)
        cpu_model = _load_cpu(
            model_size or asr_model(), Path(download_root) if download_root else asr_dir()
        )
        try:
            return run(cpu_model)
        except Exception as cpu_exc:
            raise AsrUnavailable(str(cpu_exc)) from cpu_exc


def segments_to_text(segments: list[Segment]) -> str:
    return "\n".join(segment.text for segment in segments)


def to_srt(segments: list[Segment]) -> str:
    lines: list[str] = []
    for index, segment in enumerate(segments, start=1):
        lines.append(str(index))
        lines.append(f"{_clock(segment.start_ms)} --> {_clock(segment.end_ms)}")
        lines.append(segment.text)
        lines.append("")
    return "\n".join(lines)


def _clock(ms: int) -> str:
    ms = max(0, int(ms))
    hours, rem = divmod(ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    seconds, millis = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"
