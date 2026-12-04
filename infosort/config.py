"""默认参数与路径（docs/09 §3、docs/05 §7）。"""

from __future__ import annotations

import os
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

APP_NAME = "InfoSort"

# 输出长度上限（按 style 区分；docs/05 §7.1 + 06 §2）
MAX_OUTPUT_CHARS: dict[str, int] = {"brief": 300, "standard": 1200, "digest": 1500}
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


def data_root() -> Path:
    """默认数据目录：%LOCALAPPDATA%\\InfoSort，可用 INFOSORT_DATA_ROOT 覆盖。"""
    env = os.environ.get("INFOSORT_DATA_ROOT")
    if env:
        return Path(env).expanduser()
    local = os.environ.get("LOCALAPPDATA")
    if local:
        return Path(local) / APP_NAME
    return Path.home() / ".infosort"


def db_path(root: Path | None = None) -> Path:
    return (root or data_root()) / "infosort.db"


def output_dir(root: Path | None = None) -> Path:
    return (root or data_root()) / "output"


def app_base_dir() -> Path:
    """资源根目录：源码运行时是仓库根；PyInstaller one-folder 时是 _internal。"""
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
    """T1 默认模型（3B；7B 可用 INFOSORT_T1_MODEL 覆盖）。"""
    return os.environ.get("INFOSORT_T1_MODEL", "qwen2.5:3b")
