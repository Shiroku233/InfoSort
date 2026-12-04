"""抓 B 站单视频的 info.json + 字幕（不下载视频），输出到 .demo\\real\\ytdlp。

用法（在仓库根目录）：
    uv run python scripts/fetch_bilibili.py "https://www.bilibili.com/video/BV1xx411c7mD" "https://..."

也可以一次贴 10 条；没有字幕的视频不会被跳过，只是导入后标 needs_text。
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = ROOT / ".demo" / "real" / "ytdlp"


def find_ytdlp() -> str:
    candidates = [
        Path(r"E:\DevTools\Build\uv\bin\yt-dlp.exe"),
        Path(sys.executable).parent / "yt-dlp.exe",
    ]
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    found = shutil.which("yt-dlp")
    if found:
        return found
    raise SystemExit("找不到 yt-dlp：先按 docs/11 安装（E:\\DevTools\\Build\\uv\\bin\\yt-dlp.exe）")


def main() -> int:
    parser = argparse.ArgumentParser(description="抓 B 站视频信息 + 字幕（不下载视频）")
    parser.add_argument("urls", nargs="+", help="视频链接，可多个")
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="输出目录")
    args = parser.parse_args()

    ytdlp = find_ytdlp()
    out_dir = Path(args.out).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    print(f"yt-dlp：{ytdlp}\n产物目录：{out_dir}\n")

    failures = 0
    for url in args.urls:
        print(f"抓取：{url}", flush=True)
        result = subprocess.run(
            [
                ytdlp,
                "--write-info-json",
                "--write-subs",
                "--write-auto-subs",
                "--sub-langs",
                "zh-Hans,zh-CN,zh,en",
                "--convert-subs",
                "vtt",
                "--skip-download",
                "-o",
                str(out_dir / "%(id)s" / "%(title)s.%(ext)s"),
                url,
            ],
            check=False,
        )
        if result.returncode != 0:
            failures += 1
            print(f"  失败（{result.returncode}）：{url}")

    infos = list(out_dir.rglob("*.info.json"))
    subs = [p for p in out_dir.rglob("*") if p.suffix.lower() in {".vtt", ".srt"}]
    print(f"\n完成：{len(infos)} 个 info.json，{len(subs)} 个字幕文件")
    if failures:
        print(f"有 {failures} 条失败（可能需要登录/被限流），可稍后重试。")
    if len(infos) > len(subs):
        print("提示：部分视频没有字幕，导入后会标 needs_text（只做标题级摘要），不影响使用。")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
