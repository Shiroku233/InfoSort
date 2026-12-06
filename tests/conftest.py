"""测试用样本：全部为合成数据，不含真实收藏（私有样本不入库，见 .gitignore）。

注：不使用 pytest 的 tmp_path —— 本机沙箱下 tempfile.mkdtemp（mode 0o700）会被拒绝，
统一用 work_dir 在仓库内创建可写目录。
"""

from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path

import pytest

from infosort import config

# 测试里禁止导入后自动跑 ASR（否则会真的调用 yt-dlp/网络）
os.environ.setdefault("INFOSORT_AUTO_ASR", "0")

BASE = Path(".test-tmp")


@pytest.fixture(autouse=True)
def _reset_data_root_cache() -> None:
    config.reset_data_root_cache()
    yield
    config.reset_data_root_cache()


@pytest.fixture()
def work_dir(request: pytest.FixtureRequest) -> Path:
    BASE.mkdir(exist_ok=True)
    name = re.sub(r"[^\w.-]+", "_", request.node.name)[:60] or "case"
    path = BASE / name
    if path.exists():
        shutil.rmtree(path, ignore_errors=True)
    path.mkdir(parents=True, exist_ok=True)
    return path


@pytest.fixture()
def data_root(work_dir: Path) -> Path:
    return work_dir / "data"


@pytest.fixture()
def bili_json(work_dir: Path) -> Path:
    payload = {
        "data": {
            "list": [
                {
                    "title": "如何设计一个不会吃灰的收藏系统",
                    "bvid": "BV1xx411c7mD",
                    "duration": "20:34",
                    "up_name": "示例UP",
                    "collection": "信息管理",
                    "pubdate": 1763680800,
                    "desc": "收藏不是仓库，是队列。",
                },
                {
                    "title": "第二个视频",
                    "url": "https://www.bilibili.com/video/BV1yy411c7mE?spm_id_from=333.788",
                    "duration_sec": 605,
                    "author": "另一个UP",
                    "collection": "信息管理",
                },
            ]
        }
    }
    path = work_dir / "bilishelf.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


@pytest.fixture()
def bili_csv(work_dir: Path) -> Path:
    text = (
        "title,url,duration,up_name,collection\n"
        "标题一,https://www.bilibili.com/video/BV1aa411c7mF,12:00,UP一,收藏夹A\n"
        "标题二,https://www.bilibili.com/video/BV1bb411c7mG,00:05:30,UP二,收藏夹A\n"
    )
    path = work_dir / "bilishelf.csv"
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture()
def ytdlp_dir(work_dir: Path) -> Path:
    folder = work_dir / "ytdlp"
    folder.mkdir()
    (folder / "示例视频.info.json").write_text(
        json.dumps(
            {
                "id": "BV1xx411c7mD",
                "title": "示例视频",
                "webpage_url": "https://www.bilibili.com/video/BV1xx411c7mD",
                "duration": 1234,
                "uploader": "UP主",
                "extractor_key": "BiliBili",
                "timestamp": 1763680800,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (folder / "示例视频.zh-Hans.vtt").write_text(
        "WEBVTT\n\n"
        "00:00:01.000 --> 00:00:04.000\n"
        "收藏不是仓库，是队列。\n\n"
        "00:00:04.000 --> 00:00:08.000\n"
        "因此你需要的是一套淘汰规则。\n",
        encoding="utf-8",
    )
    (folder / "无字幕视频.info.json").write_text(
        json.dumps(
            {
                "id": "BV1zz411c7mH",
                "title": "无字幕视频",
                "webpage_url": "https://www.bilibili.com/video/BV1zz411c7mH",
                "duration": 300,
                "uploader": "UP主",
                "extractor_key": "BiliBili",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return folder


@pytest.fixture()
def md_dir(work_dir: Path) -> Path:
    folder = work_dir / "md"
    folder.mkdir()
    (folder / "with-frontmatter.md").write_text(
        "---\n"
        "title: 知乎回答：如何做信息管理\n"
        "source_url: https://www.zhihu.com/question/1/answer/2\n"
        "platform: zhihu\n"
        "author: 示例作者\n"
        "date: 2026-11-20\n"
        "---\n\n"
        "# 知乎回答\n\n"
        "信息管理的关键是出口，不是入口。\n\n"
        "因此每周处理 5 条比每天刷 50 条更有效。\n",
        encoding="utf-8",
    )
    (folder / "no-frontmatter.md").write_text(
        "# 一篇没有 frontmatter 的文章\n\n正文内容，用来验证标题回退。\n",
        encoding="utf-8",
    )
    return folder
