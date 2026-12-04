"""批量抓 B 站视频的 info.json + 字幕（不下载视频）。

三种入口（可混用）：
    1) 直接贴链接：
       uv run python scripts/fetch_bilibili.py "https://www.bilibili.com/video/BV1xx"
    2) 从 BiliShelf 导出清单里读 BV/链接：
       uv run python scripts/fetch_bilibili.py --from-json .demo\\real\\bilishelf\\xxx.json
    3) 从 InfoSort 库里读（默认只抓「缺字幕」的）：
       uv run python scripts/fetch_bilibili.py --from-library
       uv run python scripts/fetch_bilibili.py --from-library --status all --limit 50

先看要抓哪些、不联网：
    uv run python scripts/fetch_bilibili.py --from-library --dry-run

说明：这是「采集助手」脚本，InfoSort 本体仍然不联网、不碰 Cookie；
需要登录才能拿字幕时，yt-dlp 自己会提示，你可以另行决定如何处理账号。
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = ROOT / ".demo" / "real" / "ytdlp"

# 直接 `python scripts/xxx.py` 时脚本目录才是 sys.path[0]，把仓库根加回来
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def find_ytdlp() -> str:
    for candidate in (
        Path(r"E:\DevTools\Build\uv\bin\yt-dlp.exe"),
        Path(sys.executable).parent / "yt-dlp.exe",
    ):
        if candidate.exists():
            return str(candidate)
    found = shutil.which("yt-dlp")
    if found:
        return found
    raise SystemExit("找不到 yt-dlp：先按 docs/11 安装（E:\\DevTools\\Build\\uv\\bin\\yt-dlp.exe）")


def urls_from_bilishelf(path: str) -> list[str]:
    from infosort import importers

    result = importers.load(Path(path))
    return [item.url for item in result.items if item.platform == "bilibili" and item.url]


def urls_from_library(data_root: str | None, status: str, limit: int) -> list[str]:
    from infosort.config import data_root as default_root
    from infosort.config import db_path
    from infosort.db import Db

    root = Path(data_root).expanduser() if data_root else default_root()
    db_file = db_path(root)
    if not db_file.exists():
        raise SystemExit(f"数据库不存在：{db_file}（先用 infosort import 导入）")
    db = Db(db_file)
    try:
        rows = db.list_items(
            platform="bilibili",
            status=None if status == "all" else status,
            limit=limit if limit and limit > 0 else 1000,
        )
        return [row["url"] for row in rows if row["url"]]
    finally:
        db.close()


def existing_urls(out_dir: Path) -> set[str]:
    from infosort.text import normalize_url

    found: set[str] = set()
    if not out_dir.exists():
        return found
    for info in out_dir.rglob("*.info.json"):
        try:
            data = json.loads(info.read_text(encoding="utf-8-sig", errors="replace"))
        except (OSError, json.JSONDecodeError):
            continue
        url = data.get("webpage_url") or data.get("original_url") or ""
        if url:
            found.add(normalize_url(str(url)))
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description="批量抓 B 站视频信息 + 字幕（不下载视频）")
    parser.add_argument("urls", nargs="*", help="视频链接，可多个")
    parser.add_argument("--from-json", help="BiliShelf 导出的 JSON，自动读里面的 BV/链接")
    parser.add_argument("--from-library", action="store_true", help="从 InfoSort 库读取")
    parser.add_argument("--data-root", help="库的数据目录（配合 --from-library）")
    parser.add_argument(
        "--status", default="needs_text", choices=["needs_text", "ready", "all"], help="库筛选状态"
    )
    parser.add_argument("--limit", type=int, default=0, help="最多抓几条（0=全部）")
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="输出目录")
    parser.add_argument("--dry-run", action="store_true", help="只列出要抓的链接")
    parser.add_argument("--force", action="store_true", help="已有 info.json 也重抓")
    parser.add_argument(
        "--cookies-from-browser",
        choices=["chrome", "edge", "firefox", "chromium", "brave", "opera", "vivaldi"],
        help="B 站字幕通常要登录：让 yt-dlp 读你浏览器的登录态（InfoSort 本身不接触 Cookie）",
    )
    parser.add_argument("--cookies", help="用导出的 cookies.txt（浏览器读不到时用）")
    args = parser.parse_args()

    urls: list[str] = list(args.urls)
    if args.cookies and not Path(args.cookies).expanduser().exists():
        raise SystemExit(f"cookies 文件不存在：{args.cookies}（先用浏览器扩展导出）")
    if args.from_json:
        urls += urls_from_bilishelf(args.from_json)
    if args.from_library:
        urls += urls_from_library(args.data_root, args.status, args.limit)
    urls = list(dict.fromkeys(urls))
    if args.limit:
        urls = urls[: args.limit]
    if not urls:
        parser.print_help()
        print("\n没找到要抓的链接：贴 URL，或用 --from-json / --from-library。")
        return 1

    out_dir = Path(args.out).expanduser().resolve()
    if args.dry_run:
        print(f"将抓取 {len(urls)} 条 → {out_dir}\n")
        for url in urls:
            print(url)
        return 0

    ytdlp = find_ytdlp()
    out_dir.mkdir(parents=True, exist_ok=True)
    print(f"yt-dlp：{ytdlp}\n产物目录：{out_dir}\n目标：{len(urls)} 条\n")
    have = existing_urls(out_dir) if not args.force else set()

    fetched = failed = skipped = 0
    for url in urls:
        from infosort.text import normalize_url

        if normalize_url(url) in have:
            skipped += 1
            print(f"跳过（已有）：{url}")
            continue
        print(f"抓取：{url}", flush=True)
        command = [
            ytdlp,
            "--write-info-json",
            "--write-subs",
            "--write-auto-subs",
            "--sub-langs",
            "zh-Hans,zh-CN,zh,zh-Hant,ai-zh,ai-en,en",
            "--convert-subs",
            "vtt",
            "--skip-download",
            "-o",
            str(out_dir / "%(id)s" / "%(title)s.%(ext)s"),
        ]
        if args.cookies_from_browser:
            command += ["--cookies-from-browser", args.cookies_from_browser]
        if args.cookies:
            command += ["--cookies", str(Path(args.cookies).expanduser())]
        command.append(url)
        result = subprocess.run(command, check=False)
        if result.returncode == 0:
            fetched += 1
        else:
            failed += 1
            print(f"  失败（{result.returncode}）：{url}")

    infos = [p for p in out_dir.rglob("*.info.json")]
    subs = [p for p in out_dir.rglob("*") if p.suffix.lower() in {".vtt", ".srt"}]
    print(f"\n完成：新抓 {fetched}，失败 {failed}，跳过 {skipped}")
    print(f"当前目录共有 {len(infos)} 个 info.json，{len(subs)} 个字幕文件")
    if len(infos) > len(subs):
        print("提示：部分视频没有字幕，导入后会标 needs_text（只做标题级摘要）。")
    if subs == [] and infos:
        print(
            "提示：一个字幕都没抓到。B 站字幕通常需要登录，"
            "重试时加 --cookies-from-browser chrome（或 edge），让 yt-dlp 用浏览器登录态。"
        )
    if failed:
        print("失败的多半是需要登录/被限流，可稍后重试或换视频。")
        if not args.cookies:
            print(
                "提示：如果报「Could not copy Chrome cookie database」，说明浏览器 cookie 读不到"
                "（新版 Chrome/Edge 的加密限制）。用浏览器扩展导出 cookies.txt，"
                "再加 --cookies 路径重试。"
            )
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
