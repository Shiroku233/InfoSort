"""定位外部命令行工具（yt-dlp / ffmpeg / ffprobe）。

查找顺序：环境变量覆盖 → PATH → 常见包管理器目录。**不写死个人机器路径**，
换机器或换安装方式时用环境变量指过去即可：

    INFOSORT_YTDLP=C:\\tools\\yt-dlp.exe
    INFOSORT_FFMPEG=C:\\tools\\ffmpeg.exe
    INFOSORT_FFPROBE=C:\\tools\\ffprobe.exe
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

_SCOOP = Path.home() / "scoop" / "shims"


def _managed_dirs() -> list[Path]:
    """InfoSort 一键安装的目录：优先于 PATH，保证用户刚装的版本会被用到。"""
    try:
        from .config import tools_dir

        return [tools_dir()]
    except Exception:  # noqa: BLE001 - 数据目录不可用时只查 PATH
        return []


def _package_dirs() -> list[Path]:
    """包管理器默认放可执行文件的目录（存在才用）。"""
    dirs: list[Path] = [_SCOOP]
    local = os.environ.get("LOCALAPPDATA")
    if local:
        dirs.append(Path(local) / "Microsoft" / "WinGet" / "Links")
        dirs.append(Path(local) / "Programs" / "yt-dlp")
    programdata = os.environ.get("PROGRAMDATA")
    if programdata:
        dirs.append(Path(programdata) / "chocolatey" / "bin")
    dirs.append(Path.home() / ".local" / "bin")
    return [directory for directory in dirs if directory.is_dir()]


def _find_in(directories: list[Path], name: str) -> str | None:
    for directory in directories:
        for filename in (name, f"{name}.exe", f"{name}.cmd", f"{name}.bat"):
            candidate = directory / filename
            if candidate.is_file():
                return str(candidate)
    return None


def find(name: str, env_var: str) -> str | None:
    """按「环境变量 → InfoSort tools/ → PATH → 包管理器目录」查找；找不到返回 None。"""
    override = os.environ.get(env_var, "").strip()
    if override:
        candidate = Path(override).expanduser()
        if candidate.is_file():
            return str(candidate)
        found = shutil.which(override)
        if found:
            return found

    managed = _find_in(_managed_dirs(), name)
    if managed:
        return managed

    found = shutil.which(name)
    if found:
        return found

    return _find_in(_package_dirs(), name)


def ytdlp() -> str | None:
    return find("yt-dlp", "INFOSORT_YTDLP")


def ffmpeg() -> str | None:
    return find("ffmpeg", "INFOSORT_FFMPEG")


def ffprobe() -> str | None:
    return find("ffprobe", "INFOSORT_FFPROBE")
