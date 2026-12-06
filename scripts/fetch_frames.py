"""为一条视频抽取关键画面，供笔记引用。

前提：条目有视频地址或本地文件；有字幕时按字幕线索选点，没有字幕则按时长均匀取点。
会临时下载低清视频，抽完即删。

用法：
    uv run python scripts/fetch_frames.py --item 92ysz0n1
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
    parser.add_argument("--count", type=int, default=0, help="0=按视频时长自动（3–8 张）")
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
            print("没有字幕：本次会按视频时长均匀取点。")
    finally:
        db.close()

    out_root = Path(args.out_root).expanduser() if args.out_root else None
    result = media.extract_frames(
        root,
        item["id"],
        args.count or None,
        keep_video=args.keep_video,
        out_root=out_root,
    )
    print(f"完成：{result['frames']}/{result.get('planned', '?')} 张画面 → {result['dir']}")
    print("重新运行 summarize，笔记会自动带上「关键画面」。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
