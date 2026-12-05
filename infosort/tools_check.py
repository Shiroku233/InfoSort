"""检测外部工具（yt-dlp / ffmpeg / ffprobe），只检测不打包。"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from . import media


def _resolve(candidate: str) -> str | None:
    if not candidate:
        return None
    path = Path(candidate)
    if path.is_file():
        return str(path)
    found = shutil.which(candidate)
    return found


def _version(command: str | None, args: list[str], timeout: float = 10.0) -> dict:
    if not command:
        return {"found": False, "path": "", "version": ""}
    try:
        result = subprocess.run(
            [command, *args],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        output = (result.stdout or result.stderr or "").strip().splitlines()
        version = output[0].strip() if output else ""
        return {"found": True, "path": command, "version": version[:160]}
    except (OSError, subprocess.SubprocessError):
        return {"found": False, "path": command, "version": ""}


def status() -> dict:
    ytdlp = _resolve(media.find_ytdlp())
    ffmpeg = _resolve(media.find_ffmpeg()) if _has_ffmpeg() else None
    ffprobe = _resolve(media.find_ffprobe())
    return {
        "yt_dlp": _version(ytdlp, ["--version"]),
        "ffmpeg": _version(ffmpeg, ["-version"]),
        "ffprobe": _version(ffprobe, ["-version"]),
        "hints": {
            "yt_dlp": "winget install yt-dlp.yt-dlp    # 或 uv tool install yt-dlp",
            "ffmpeg": "winget install Gyan.FFmpeg      # ffprobe 会一起装",
            "restart": "装完后重启 InfoSort，再回设置页点“重新检测”。",
        },
    }


def _has_ffmpeg() -> bool:
    try:
        media.find_ffmpeg()
        return True
    except Exception:  # noqa: BLE001
        return False
