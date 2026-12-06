"""为一条视频抽取关键画面，供笔记引用。

前提：该条目已有字幕（分段）；会临时下载最低画质视频，抽完即删。

用法：
    uv run python scripts/fetch_frames.py --item 92ysz0n1 --count 4
    uv run python scripts/fetch_frames.py --item 92ysz0n1 --count 6 --keep-video

生成到 <数据目录>/output/assets/<短id>/shot-<秒>.jpg；
然后重新运行 summarize，笔记会自动加上「关键画面」并嵌入图片。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from infosort import media
from infosort.config import data_root, db_path
from infosort.db import Db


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
        if not db.get_segments(item["id"]):
            raise SystemExit("该条目还没有字幕：先补文字（infosort asr 或 scripts/asr_library.py）")
    finally:
        db.close()

    out_root = Path(args.out_root).expanduser() if args.out_root else None
    result = media.extract_frames(
        root,
        item["id"],
        args.count,
        keep_video=args.keep_video,
        out_root=out_root,
    )
    print(f"完成：{result['frames']} 张画面 → {result['dir']}")
    print("重新运行 summarize，笔记会自动带上「关键画面」。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
