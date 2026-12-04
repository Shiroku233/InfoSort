"""素材处理：补 ASR 字幕、抽关键画面（供 CLI 脚本与 Web API 共用）。"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from . import asr
from .config import db_path, output_dir
from .db import Db


def find_ytdlp() -> str:
    for candidate in (
        Path(r"E:\DevTools\Build\uv\bin\yt-dlp.exe"),
        Path(shutil.which("yt-dlp") or ""),
    ):
        if candidate and candidate.exists():
            return str(candidate)
    return "yt-dlp"


def find_ffmpeg() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    for candidate in (
        Path(r"E:\DevTools\Build\scoop\shims\ffmpeg.exe"),
        Path(r"E:\DevTools\Build\scoop\apps\ffmpeg\current\bin\ffmpeg.exe"),
    ):
        if candidate.exists():
            return str(candidate)
    raise RuntimeError("找不到 ffmpeg")


def _media_dir(root: Path) -> Path:
    path = Path(root) / "tmp" / "media"
    path.mkdir(parents=True, exist_ok=True)
    return path


def transcribe_item(
    root: Path,
    item_id: str,
    *,
    language: str = "zh",
    model: str | None = None,
    force: bool = False,
) -> dict:
    """下载音频 → ASR → 写回条目（状态 ready）。返回统计信息。"""
    if not asr.available():
        raise RuntimeError("faster-whisper 未安装：uv sync --extra asr")
    db = Db(db_path(root))
    audio: Path | None = None
    try:
        item = db.get_item(item_id)
        if item is None:
            raise RuntimeError("条目不存在")
        existing = db.get_text(item_id)
        if existing and existing["kind"] == "subtitle" and not force:
            return {"item_id": item_id, "skipped": True, "chars": existing["char_count"]}
        description = ""
        if existing and existing["kind"] in {"description", "article"}:
            description = existing["text"][:500]
        audio = _media_dir(root) / f"{item_id[-8:].lower()}.m4a"
        if not audio.exists():
            result = subprocess.run(
                [find_ytdlp(), "-f", "bestaudio", "--no-playlist", "-o", str(audio), item["url"]],
                check=False,
            )
            if result.returncode != 0 or not audio.exists():
                raise RuntimeError("音频下载失败（可能需要登录或视频失效）")
        prompt = asr.build_initial_prompt(item["title"], description)
        segments = asr.transcribe(
            audio, model_size=model, language=language, initial_prompt=prompt
        )
        text = asr.segments_to_text(segments)
        db.set_text(item_id, "subtitle", text, language)
        db.add_segments(item_id, segments)
        db.conn.execute(
            "UPDATE items SET status='ready', content_type='subtitle' WHERE id=?",
            (item_id,),
        )
        db.conn.commit()
        db.index_item(item_id, item["title"], text)
        return {"item_id": item_id, "segments": len(segments), "chars": len(text)}
    finally:
        db.close()
        if audio is not None:
            audio.unlink(missing_ok=True)


def extract_frames(
    root: Path,
    item_id: str,
    count: int = 4,
    *,
    keep_video: bool = False,
) -> dict:
    """低清下载视频 → 在字幕时间点抽帧 → 写到 output/assets/<短id>/。"""
    db = Db(db_path(root))
    video: Path | None = None
    try:
        item = db.get_item(item_id)
        if item is None:
            raise RuntimeError("条目不存在")
        segments = db.get_segments(item_id)
        if not segments:
            raise RuntimeError("还没有字幕：先补 ASR")
        duration = segments[-1]["end_ms"] or segments[-1]["start_ms"]
        stored = db.get_setting("output_dir")
        out_root = Path(stored) if stored else output_dir(root)
    finally:
        db.close()

    count = max(2, min(int(count), 12))
    timestamps: list[int] = []
    for index in range(count):
        target = int(duration * ((index + 0.5) / count) / 1000)
        nearest = min(segments, key=lambda seg: abs((seg["start_ms"] or 0) // 1000 - target))
        timestamps.append((nearest["start_ms"] or 0) // 1000)

    sid = item_id[-8:].lower()
    assets = out_root / "assets" / sid
    assets.mkdir(parents=True, exist_ok=True)
    video = _media_dir(root) / f"{sid}.mp4"
    if not video.exists():
        result = subprocess.run(
            [
                find_ytdlp(),
                "-f",
                "bv*[height<=480]+ba/b[height<=480]/bv*+ba/b",
                "--merge-output-format",
                "mp4",
                "--no-playlist",
                "-o",
                str(video),
                item["url"],
            ],
            check=False,
        )
        if result.returncode != 0 or not video.exists():
            raise RuntimeError("视频下载失败（可能需要登录或视频失效）")
    ffmpeg = find_ffmpeg()
    written = 0
    for seconds in timestamps:
        target = assets / f"shot-{seconds:06d}.jpg"
        subprocess.run(
            [
                ffmpeg, "-y", "-loglevel", "error", "-ss", str(seconds), "-i", str(video),
                "-frames:v", "1", "-vf", "scale=960:-1", "-q:v", "3", str(target),
            ],
            check=False,
        )
        if target.exists():
            written += 1
    if not keep_video:
        video.unlink(missing_ok=True)
    return {"item_id": item_id, "frames": written, "dir": str(assets)}
