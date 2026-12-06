"""检测外部工具（yt-dlp / ffmpeg / ffprobe）：只检测，不打包、不安装。"""

from __future__ import annotations

import subprocess

from . import toolpaths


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
    return {
        "yt_dlp": _version(toolpaths.ytdlp(), ["--version"]),
        "ffmpeg": _version(toolpaths.ffmpeg(), ["-version"]),
        "ffprobe": _version(toolpaths.ffprobe(), ["-version"]),
        "hints": {
            "yt_dlp": "winget install yt-dlp.yt-dlp    # 或 uv tool install yt-dlp",
            "ffmpeg": "winget install Gyan.FFmpeg      # ffprobe 会一起装",
            "restart": "装完后重启 InfoSort，再回设置页点“重新检测”。",
        },
    }
