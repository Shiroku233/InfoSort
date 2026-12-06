"""从 ModelScope 下载 faster-whisper 模型（默认 medium）到数据目录。

用法：
    uv run python scripts/download_whisper.py                    # medium → <数据目录>/models/whisper/medium
    uv run python scripts/download_whisper.py --model small --dest D:\\models\\small
    uv run python scripts/download_whisper.py --dry-run
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from pathlib import Path

API = "https://modelscope.cn/api/v1/models/{repo}/repo/files?Revision=master"
FILE = "https://modelscope.cn/models/{repo}/resolve/master/{name}"
REPOS = {
    "medium": "Systran/faster-whisper-medium",
    "small": "Systran/faster-whisper-small",
}


def list_files(repo: str) -> list[dict]:
    with urllib.request.urlopen(API.format(repo=repo), timeout=30) as response:
        data = json.loads(response.read().decode("utf-8"))
    return [f for f in data["Data"]["Files"] if f["Name"].endswith((".bin", ".json", ".txt"))]


def download(repo: str, name: str, target: Path) -> None:
    url = FILE.format(repo=repo, name=name)
    tmp = target.with_suffix(target.suffix + ".part")
    with urllib.request.urlopen(url, timeout=60) as response, tmp.open("wb") as fh:
        total = int(response.headers.get("Content-Length") or 0)
        done = 0
        while chunk := response.read(4 * 1024 * 1024):
            fh.write(chunk)
            done += len(chunk)
            if total:
                print(f"\r  {name}: {done * 100 // total}%", end="", flush=True)
    tmp.replace(target)
    print(f"\r  {name}: {target.stat().st_size / 1024 / 1024:.1f} MB")


def main() -> int:
    parser = argparse.ArgumentParser(description="从 ModelScope 下载 faster-whisper 模型")
    parser.add_argument("--model", default="medium", choices=sorted(REPOS))
    parser.add_argument("--dest", help="模型根目录（默认 <数据目录>/models/whisper）")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    repo = REPOS[args.model]
    if args.dest:
        dest = Path(args.dest).expanduser()
    else:
        from infosort.config import asr_dir

        dest = asr_dir()
    target = dest / args.model
    files = list_files(repo)
    print(f"{repo} → {target}")
    for info in files:
        print(f"  {info['Name']}  {info['Size'] / 1024 / 1024:.1f} MB")
    if args.dry_run:
        return 0
    target.mkdir(parents=True, exist_ok=True)
    for info in files:
        name = info["Name"]
        destination = target / name
        if destination.exists() and destination.stat().st_size == info["Size"]:
            print(f"  {name}: 已存在，跳过")
            continue
        download(repo, name, destination)
    print(f"完成：{target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
