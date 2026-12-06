"""默认参数与路径（docs/09 §3、docs/05 §7）。"""

from __future__ import annotations

import os
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

APP_NAME = "InfoSort"

# 输出长度上限（按 style 区分；docs/05 §7.1 + 06 §2）
MAX_OUTPUT_CHARS: dict[str, int] = {"brief": 300, "standard": 1200, "digest": 1500}
# AI 笔记允许更长（用户已确认放宽）；仍按 style 区分
MAX_OUTPUT_CHARS_T1: dict[str, int] = {"brief": 1500, "standard": 5000, "digest": 2500}
MAX_POINTS_BY_STYLE: dict[str, int] = {"brief": 5, "standard": 7, "digest": 5}

# T0 分块预算：24k 字 / 6 块
CHUNK_CHARS = 4000


@dataclass
class Policy:
    """一次运行的限制集合，对应 docs/05 §7.1。"""

    max_items_per_run: int = 20
    max_total_duration_min: int = 120
    max_item_duration_min: int = 90
    max_input_chars_per_item: int = 24_000
    max_chunks_per_item: int = 6
    max_llm_calls_per_run: int = 40
    max_llm_calls_per_item: int = 4
    max_runs_per_day: int = 10
    asr_enabled: bool = False
    max_asr_min_per_day: int = 0
    max_output_chars: dict[str, int] = field(default_factory=lambda: dict(MAX_OUTPUT_CHARS))
    max_storage_mb: int = 500

    def as_dict(self) -> dict:
        return asdict(self)


_data_root: Path | None = None


def _writable(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".write-test"
        probe.write_text("x", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


def reset_data_root_cache() -> None:
    global _data_root
    _data_root = None


def data_root() -> Path:
    """数据目录：环境变量优先；冻结版优先复用 exe 旁边的仓库 data/。

    顺序：INFOSORT_DATA_ROOT → 仓库 data（存在 infosort.db 时）→ %LOCALAPPDATA%\\InfoSort
    → exe 同级的 data/ → 用户主目录。绝不落到 _internal（打包临时资源目录）。
    """
    global _data_root
    if _data_root is not None:
        return _data_root
    env = os.environ.get("INFOSORT_DATA_ROOT")
    candidates: list[Path] = []
    if env:
        candidates.append(Path(env).expanduser())
    else:
        repo_data = _repo_data_dir()
        if repo_data is not None:
            candidates.append(repo_data)
        local = os.environ.get("LOCALAPPDATA")
        if local:
            candidates.append(Path(local) / APP_NAME)
        candidates.append(exe_dir() / "data")
        candidates.append(Path.home() / APP_NAME)
    for candidate in candidates:
        if _writable(candidate):
            _data_root = candidate
            return candidate
    raise RuntimeError("找不到可写的数据目录，请设置 INFOSORT_DATA_ROOT")


def _repo_data_dir() -> Path | None:
    """源码运行时是仓库 data/；冻结版优先 exe 同级的 data/，再兼容旧的 dist/InfoSort/../../data。"""
    if not getattr(sys, "frozen", False):
        return Path(__file__).resolve().parent.parent / "data"
    for candidate in (exe_dir() / "data", exe_dir().parent.parent / "data"):
        if (candidate / "infosort.db").exists():
            return candidate
    return None


def exe_dir() -> Path:
    """exe 所在目录（打包后是 dist/InfoSort；源码运行时是仓库根）。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def db_path(root: Path | None = None) -> Path:
    return (root or data_root()) / "infosort.db"


def output_dir(root: Path | None = None) -> Path:
    return (root or data_root()) / "output"


def tools_dir() -> Path:
    """一键安装的外部工具存放目录：<数据目录>/tools。"""
    return data_root() / "tools"


def app_base_dir() -> Path:
    """打包资源目录：源码运行时是仓库根；PyInstaller one-folder 时是 _internal。

    注意：数据目录不要用这里，用 exe_dir()/data，避免写进 _internal。
    """
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent.parent


def templates_dir() -> Path:
    return app_base_dir() / "infosort" / "templates"


def frontend_dist() -> Path:
    return app_base_dir() / "frontend" / "dist"


def ollama_url() -> str:
    """T1 本地模型地址（默认 Ollama；只连本机）。"""
    return os.environ.get("INFOSORT_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")


def t1_model() -> str:
    """T1 默认模型：本机装的是 7B 就用 7B；可用 INFOSORT_T1_MODEL 覆盖。"""
    return os.environ.get("INFOSORT_T1_MODEL", "qwen2.5:7b")


def asr_model() -> str:
    """ASR 模型：环境变量优先；其次数据目录里的 medium；都没有就返回模型名（会触发下载）。"""
    env = os.environ.get("INFOSORT_ASR_MODEL")
    if env:
        return env
    local = asr_dir() / "medium"
    return str(local) if local.is_dir() else "medium"


def asr_dir() -> Path:
    """ASR 模型缓存目录：默认放在数据目录（AppData/InfoSort/models/whisper）。"""
    env = os.environ.get("INFOSORT_ASR_DIR")
    if env:
        return Path(env).expanduser()
    return data_root() / "models" / "whisper"
