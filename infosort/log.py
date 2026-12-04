"""日志：写 <data_root>/logs/infosort.log；只记条数/错误，不记正文全文（docs/05 §13）。

调用方约定：消息里不要带条目标题/正文；URL 只记 host+path（去 query）。
"""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

LOGGER_NAME = "infosort"
_LOGGER = logging.getLogger(LOGGER_NAME)
_LOGGER.propagate = False


def setup(root: str | Path, *, force: bool = False, level: int = logging.INFO) -> logging.Logger:
    """配置文件日志（幂等；force=True 用于测试/切换目录）。"""
    if _LOGGER.handlers and not force:
        return _LOGGER
    if force:
        for handler in list(_LOGGER.handlers):
            handler.close()
            _LOGGER.removeHandler(handler)
    log_dir = Path(root) / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(
        log_dir / "infosort.log",
        maxBytes=1_000_000,
        backupCount=3,
        encoding="utf-8",
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    _LOGGER.addHandler(handler)
    _LOGGER.setLevel(level)
    return _LOGGER


def get_logger() -> logging.Logger:
    return _LOGGER


def redact_url(url: str) -> str:
    """日志用 URL：去 query 与 fragment（可能含 token/分享参数）。"""
    parts = urlsplit(url or "")
    if not parts.scheme or not parts.netloc:
        return ""
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


def safe(value: object, limit: int = 200) -> str:
    """压掉换行并截断，防止一条错误把正文带进日志。"""
    text = " ".join(str(value).split())
    return text[:limit]
