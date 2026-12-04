"""为库里「缺字幕」的 B 站条目下载音频并本地 ASR（单进程，模型只加载一次）。

用法：
    uv run python scripts/asr_library.py --limit 3
    uv run python scripts/asr_library.py --limit 5 --keep-audio --out-srt-dir .demo/real/asr

说明：这是采集助手脚本，InfoSort 本体不联网；音频临时文件默认用完即删。
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from infosort import asr
from infosort.config import asr_model, data_root, db_path
from infosort.db import Db


def find_ytdlp() -> str:
    candidates = [
        Path(r"E:\DevTools\Build\uv\bin\yt-dlp.exe"),
        Path(sys.executable).parent / "yt-dlp.exe",
    ]
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    return "yt-dlp"


def main() -> int:
    parser = argparse.ArgumentParser(description="批量 ASR：缺字幕条目 → 音频 → 字幕写回库")
    parser.add_argument("--data-root")
    parser.add_argument("--limit", type=int, default=3, help="这次处理几条（默认 3，避免一次跑太久）")
    parser.add_argument("--status", default="needs_text")
    parser.add_argument("--lang", default="zh")
    parser.add_argument("--model", help="模型尺寸或本地目录（默认 INFOSORT_ASR_MODEL/medium）")
    parser.add_argument("--keep-audio", action="store_true")
    parser.add_argument("--out-srt-dir", help="把 SRT 另存到这个目录")
    args = parser.parse_args()

    root = Path(args.data_root).expanduser() if args.data_root else data_root()
    db_file = db_path(root)
    if not db_file.exists():
        raise SystemExit(f"数据库不存在：{db_file}（先 import）")
    if not asr.available():
        raise SystemExit("faster-whisper 未安装：uv run uv sync --extra asr")

    audio_dir = ROOT / ".demo" / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    srt_dir = Path(args.out_srt_dir).expanduser() if args.out_srt_dir else None
    if srt_dir:
        srt_dir.mkdir(parents=True, exist_ok=True)

    db = Db(db_file)
    try:
        rows = db.list_items(platform="bilibili", status=args.status, limit=args.limit)
        if not rows:
            print(f"没有 status={args.status} 的 bilibili 条目")
            return 0
        print(f"待处理 {len(rows)} 条；模型 {args.model or asr_model()}\n")
        for index, row in enumerate(rows, start=1):
            item_id = row["id"]
            url = row["url"]
            audio = audio_dir / f"{item_id[-8:].lower()}.m4a"
            print(f"[{index}/{len(rows)}] {row['title'][:50]}")
            if not audio.exists():
                command = [
                    find_ytdlp(),
                    "-f",
                    "bestaudio",
                    "--no-playlist",
                    "-o",
                    str(audio),
                    url,
                ]
                result = subprocess.run(command, check=False)
                if result.returncode != 0 or not audio.exists():
                    print("  下载音频失败，跳过")
                    continue
            started = time.perf_counter()
            description = ""
            text_row = db.get_text(item_id)
            if text_row and text_row["kind"] == "description":
                description = text_row["text"][:500]
            prompt = asr.build_initial_prompt(row["title"], description)
            try:
                segments = asr.transcribe(
                    audio,
                    model_size=args.model,
                    language=args.lang,
                    initial_prompt=prompt,
                )
            except asr.AsrUnavailable as exc:
                print(f"  ASR 失败：{exc}")
                continue
            text = asr.segments_to_text(segments)
            db.set_text(item_id, "subtitle", text, args.lang)
            db.add_segments(item_id, segments)
            db.conn.execute(
                "UPDATE items SET status='ready', content_type='subtitle' WHERE id=?",
                (item_id,),
            )
            db.conn.commit()
            db.index_item(item_id, row["title"], text)
            if srt_dir:
                (srt_dir / f"{item_id[-8:].lower()}.srt").write_text(
                    asr.to_srt(segments), encoding="utf-8"
                )
            if not args.keep_audio:
                audio.unlink(missing_ok=True)
            print(
                f"  {len(segments)} 段，{len(text)} 字，"
                f"{round(time.perf_counter() - started, 1)}s"
            )
        print("\n完成。")
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
