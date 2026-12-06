"""为库里「缺字幕」的 B 站条目批量补文字（单进程，模型只加载一次）。

用法：
    uv run python scripts/asr_library.py --limit 3
    uv run python scripts/asr_library.py --limit 5 --keep-audio --out-srt-dir .demo/real/asr

说明：这是批量补录助手；单条补文字可直接用 Web 界面或 `infosort asr`。
音频临时文件默认用完即删。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from infosort import asr, media
from infosort.config import data_root, db_path
from infosort.db import Db


def main() -> int:
    parser = argparse.ArgumentParser(description="批量 ASR：缺字幕条目 → 音频 → 字幕写回库")
    parser.add_argument("--data-root")
    parser.add_argument(
        "--limit", type=int, default=3, help="这次处理几条（默认 3，避免一次跑太久）"
    )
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
        raise SystemExit("faster-whisper 未安装：uv sync --extra asr")

    srt_dir = Path(args.out_srt_dir).expanduser() if args.out_srt_dir else None
    db = Db(db_file)
    try:
        rows = db.list_items(platform="bilibili", status=args.status, limit=args.limit)
        if not rows:
            print(f"没有 status={args.status} 的 bilibili 条目")
            return 0
        print(f"待处理 {len(rows)} 条；模型 {args.model or '默认'}\n")
        for index, row in enumerate(rows, start=1):
            item_id = row["id"]
            srt_path = srt_dir / f"{item_id[-8:].lower()}.srt" if srt_dir else None
            print(f"[{index}/{len(rows)}] {row['title'][:50]}")
            try:
                result = media.transcribe_item(
                    root,
                    item_id,
                    language=args.lang,
                    model=args.model,
                    keep_audio=args.keep_audio,
                    srt_path=srt_path,
                )
            except Exception as exc:  # noqa: BLE001 - 单条失败继续下一条
                print(f"  失败：{exc}")
                continue
            if result.get("skipped"):
                print("  已有字幕，跳过")
                continue
            print(f"  {result['segments']} 段，{result['chars']} 字")
        print("\n完成。")
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
