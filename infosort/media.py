"""素材处理：补 ASR 字幕、抽关键画面（供 CLI 脚本与 Web API 共用）。"""

from __future__ import annotations

import subprocess
from pathlib import Path

from . import asr, toolpaths
from .config import db_path, output_dir
from .db import Db

MAX_MEDIA_SECONDS = 90 * 60


def _ensure_duration(seconds: int) -> None:
    """边界：不处理超过 1.5 小时的视频（网课请按 P 拆成条目）。"""
    if seconds and seconds > MAX_MEDIA_SECONDS:
        raise RuntimeError(
            f"视频约 {seconds // 60} 分钟，超过 90 分钟上限；按边界不处理，请按 P 分段导入"
        )


def find_ytdlp() -> str:
    """返回 yt-dlp 路径；没装时返回命令名（由子进程报错，不在这里崩）。"""
    return toolpaths.ytdlp() or "yt-dlp"


def find_ffmpeg() -> str:
    found = toolpaths.ffmpeg()
    if not found:
        raise RuntimeError("找不到 ffmpeg：装好后加入 PATH，或设 INFOSORT_FFMPEG")
    return found


def find_ffprobe() -> str:
    return toolpaths.ffprobe() or ""


def _probe_duration(video: Path) -> int:
    """没有字幕时用视频时长兜底，返回秒；失败返回 0。"""
    ffprobe = find_ffprobe()
    if not ffprobe:
        return 0
    result = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=nw=1:nk=1",
            str(video),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    try:
        return int(float(result.stdout.strip()))
    except (TypeError, ValueError):
        return 0


def frame_timestamps(segments: list[dict], duration: int, count: int) -> list[int]:
    """优先用字幕时间点；没有字幕就按时长均匀取点。"""
    count = max(2, min(int(count), 12))
    if segments:
        duration = duration or (segments[-1]["end_ms"] or segments[-1]["start_ms"]) // 1000
        stamps: list[int] = []
        for index in range(count):
            target = int(duration * ((index + 0.5) / count))
            nearest = min(segments, key=lambda seg: abs((seg["start_ms"] or 0) // 1000 - target))
            stamps.append((nearest["start_ms"] or 0) // 1000)
        return stamps
    if duration <= 0:
        return []
    return [max(0, int(duration * ((index + 0.5) / count))) for index in range(count)]


def _segments_as_dicts(db: Db, item_id: str) -> list[dict]:
    return [dict(row) for row in db.get_segments(item_id)]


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
    keep_audio: bool = False,
    srt_path: Path | None = None,
) -> dict:
    """下载音频 → ASR → 写回条目（状态 ready）。返回统计信息。"""
    if not asr.available():
        raise RuntimeError("faster-whisper 未安装：uv sync --extra asr")
    db = Db(db_path(root))
    temp_audio: Path | None = None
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
        local = db.get_media_path(item_id)
        if local and Path(local).is_file():
            audio = Path(local)
        else:
            if not item["url"]:
                raise RuntimeError("条目既没有视频地址，也没有本地文件")
            temp_audio = _media_dir(root) / f"{item_id[-8:].lower()}.m4a"
            if not temp_audio.exists():
                result = subprocess.run(
                    [
                        find_ytdlp(),
                        "-f",
                        "bestaudio",
                        "--no-playlist",
                        "-o",
                        str(temp_audio),
                        item["url"],
                    ],
                    check=False,
                )
                if result.returncode != 0 or not temp_audio.exists():
                    raise RuntimeError("音频下载失败（可能需要登录或视频失效）")
            audio = temp_audio
        prompt = asr.build_initial_prompt(item["title"], description)
        _ensure_duration(item["duration_sec"] or _probe_duration(audio))
        segments = asr.transcribe(audio, model_size=model, language=language, initial_prompt=prompt)
        text = asr.segments_to_text(segments)
        db.set_text(item_id, "subtitle", text, language)
        db.add_segments(item_id, segments)
        db.conn.execute(
            "UPDATE items SET status='ready', content_type='subtitle' WHERE id=?",
            (item_id,),
        )
        db.conn.commit()
        db.index_item(item_id, item["title"], text)
        if srt_path is not None:
            srt_path.parent.mkdir(parents=True, exist_ok=True)
            srt_path.write_text(asr.to_srt(segments), encoding="utf-8")
        return {"item_id": item_id, "segments": len(segments), "chars": len(text)}
    finally:
        db.close()
        if temp_audio is not None and not keep_audio:
            temp_audio.unlink(missing_ok=True)


def extract_frames(
    root: Path,
    item_id: str,
    count: int = 4,
    *,
    keep_video: bool = False,
    out_root: Path | None = None,
) -> dict:
    """低清下载视频 → 在字幕时间点抽帧 → 写到 output/assets/<短id>/。"""
    db = Db(db_path(root))
    video: Path | None = None
    local_video = False
    try:
        item = db.get_item(item_id)
        if item is None:
            raise RuntimeError("条目不存在")
        segments = _segments_as_dicts(db, item_id)
        stored = db.get_setting("output_dir")
        target_root = out_root or (Path(stored) if stored else output_dir(root))
        duration = item["duration_sec"] or 0
        local = db.get_media_path(item_id)
        video = Path(local) if local else None
        local_video = bool(video and video.is_file())
        if not local_video:
            video = None
    finally:
        db.close()

    if not local_video and not item["url"]:
        raise RuntimeError("条目没有视频地址，也没有本地文件")

    sid = item_id[-8:].lower()
    assets = target_root / "assets" / sid
    assets.mkdir(parents=True, exist_ok=True)
    if video is None:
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
    if not duration:
        duration = _probe_duration(video)
    _ensure_duration(duration)
    timestamps = frame_timestamps(segments, duration, count)
    if not timestamps:
        if not local_video:
            video.unlink(missing_ok=True)
        raise RuntimeError("读不出视频时长，无法抽画面")
    ffmpeg = find_ffmpeg()
    written = 0
    for seconds in timestamps:
        target = assets / f"shot-{seconds:06d}.jpg"
        subprocess.run(
            [
                ffmpeg,
                "-y",
                "-loglevel",
                "error",
                "-ss",
                str(seconds),
                "-i",
                str(video),
                "-frames:v",
                "1",
                "-vf",
                "scale=960:-1",
                "-q:v",
                "3",
                str(target),
            ],
            check=False,
        )
        if target.exists():
            written += 1
    if not keep_video and not local_video:
        video.unlink(missing_ok=True)
    return {"item_id": item_id, "frames": written, "dir": str(assets)}
