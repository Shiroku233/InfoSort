"""为一条视频抽取关键画面，供笔记引用。

前提：该条目已有 ASR 字幕（分段）；会临时下载最低画质视频，抽完即删。

用法：
    uv run python scripts/fetch_frames.py --item 92ysz0n1 --count 4
    uv run python scripts/fetch_frames.py --item 92ysz0n1 --count 6 --keep-video

生成到 <数据目录>/output/assets/<短id>/shot-<秒>.jpg；
然后重新运行 summarize，笔记会自动加上「关键画面」并嵌入图片。
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from infosort.config import data_root, db_path, output_dir
from infosort.db import Db


def find_ytdlp() -> str:
    for candidate in (
        Path(r"E:\DevTools\Build\uv\bin\yt-dlp.exe"),
        Path(sys.executable).parent / "yt-dlp.exe",
    ):
        if candidate.exists():
            return str(candidate)
    return "yt-dlp"


def find_ffmpeg() -> str:
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        return ffmpeg
    for candidate in (
        Path(r"E:\DevTools\Build\scoop\shims\ffmpeg.exe"),
        Path(r"E:\DevTools\Build\scoop\apps\ffmpeg\current\bin\ffmpeg.exe"),
    ):
        if candidate.exists():
            return str(candidate)
    raise SystemExit("找不到 ffmpeg")


def main() -> int:
    parser = argparse.ArgumentParser(description="为条目抽关键画面")
    parser.add_argument("--item", required=True, help="条目 id 或短后缀")
    parser.add_argument("--count", type=int, default=6)
    parser.add_argument("--data-root")
    parser.add_argument("--out-root", help="默认 <数据目录>/output")
    parser.add_argument("--keep-video", action="store_true")
    args = parser.parse_args()

    root = Path(args.data_root).expanduser() if args.data_root else data_root()
    db = Db(db_path(root))
    try:
        rows = db.conn.execute(
            "SELECT * FROM items WHERE id LIKE ? LIMIT 2", (f"%{args.item.lower()}",)
        ).fetchall()
        if len(rows) != 1:
            raise SystemExit(f"找不到唯一条目：{args.item}")
        item = rows[0]
        segments = db.get_segments(item["id"])
        if not segments:
            raise SystemExit("该条目还没有 ASR 字幕：先跑 scripts/asr_library.py 或 infosort asr")
        duration = segments[-1]["end_ms"] or segments[-1]["start_ms"]
    finally:
        db.close()

    count = max(2, args.count)
    timestamps = []
    for index in range(count):
        ratio = (index + 0.5) / count
        target = int(duration * ratio / 1000)
        nearest = min(segments, key=lambda seg: abs((seg["start_ms"] or 0) // 1000 - target))
        timestamps.append((nearest["start_ms"] or 0) // 1000)

    sid = item["id"][-8:].lower()
    out_root = Path(args.out_root).expanduser() if args.out_root else output_dir(root)
    assets = out_root / "assets" / sid
    assets.mkdir(parents=True, exist_ok=True)

    video_dir = ROOT / ".demo" / "video"
    video_dir.mkdir(parents=True, exist_ok=True)
    video = video_dir / f"{sid}.mp4"
    if not video.exists():
        print(f"下载最低画质视频：{item['url']}")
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
            raise SystemExit("视频下载失败（可能需登录或已失效）")

    ffmpeg = find_ffmpeg()
    for seconds in timestamps:
        target = assets / f"shot-{seconds:06d}.jpg"
        print(f"抽帧 {seconds // 60:02d}:{seconds % 60:02d} → {target.name}")
        subprocess.run(
            [
                ffmpeg, "-y", "-loglevel", "error", "-ss", str(seconds), "-i", str(video),
                "-frames:v", "1", "-vf", "scale=960:-1", "-q:v", "3", str(target),
            ],
            check=False,
        )
    if not args.keep_video:
        video.unlink(missing_ok=True)

    print(f"\n完成：{len(timestamps)} 张画面 → {assets}")
    print("重新运行 summarize，笔记会自动带上「关键画面」。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
