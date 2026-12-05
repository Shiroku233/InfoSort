from __future__ import annotations

import json
from pathlib import Path

from infosort import importers


def test_bili_json_aliases_and_nested(bili_json: Path) -> None:
    result = importers.load(bili_json)
    assert len(result.items) == 2
    first, second = result.items
    assert first.platform == "bilibili"
    assert first.title.startswith("如何设计")
    assert first.duration_sec == 1234
    assert first.url == "https://www.bilibili.com/video/BV1xx411c7mD"
    assert first.author == "示例UP"
    assert first.collection == "信息管理"
    assert second.duration_sec == 605
    assert "spm_id_from" not in second.url


def test_bili_csv(bili_csv: Path) -> None:
    result = importers.load(bili_csv)
    assert len(result.items) == 2
    assert result.items[0].duration_sec == 720
    assert result.items[1].duration_sec == 330
    assert result.items[0].collection == "收藏夹A"


def test_ytdlp_folder_with_and_without_subtitles(ytdlp_dir: Path) -> None:
    result = importers.load(ytdlp_dir)
    assert len(result.items) == 2
    with_subs = next(i for i in result.items if i.title == "示例视频")
    without = next(i for i in result.items if i.title == "无字幕视频")
    assert with_subs.platform == "bilibili"
    assert with_subs.duration_sec == 1234
    assert len(with_subs.segments) == 2
    assert "淘汰规则" in with_subs.content
    assert with_subs.lang == "zh-Hans"
    assert without.content == ""
    assert without.content_type == "none"


def test_markdown_frontmatter_and_heading_fallback(md_dir: Path) -> None:
    result = importers.load(md_dir)
    assert len(result.items) == 2
    first = next(i for i in result.items if i.title.startswith("知乎回答"))
    assert first.platform == "zhihu"
    assert first.author == "示例作者"
    assert "信息管理的关键" in first.content
    fallback = next(i for i in result.items if i.title.startswith("一篇"))
    assert fallback.title == "一篇没有 frontmatter 的文章"


def test_ytdlp_prefers_ai_subtitles(work_dir: Path) -> None:
    folder = work_dir / "ai-subs"
    folder.mkdir()
    (folder / "视频.info.json").write_text(
        json.dumps(
            {
                "id": "BV1aa411c7mZ",
                "title": "视频",
                "webpage_url": "https://www.bilibili.com/video/BV1aa411c7mZ",
                "duration": 300,
                "extractor_key": "BiliBili",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (folder / "视频.ai-zh.vtt").write_text(
        "WEBVTT\n\n00:00:01.000 --> 00:00:03.000\nAI 字幕内容。\n", encoding="utf-8"
    )
    item = importers.load(folder).items[0]
    assert item.lang == "ai-zh"
    assert "AI 字幕内容" in item.content


def test_ytdlp_multipart_gets_unique_id(work_dir: Path) -> None:
    folder = work_dir / "course"
    folder.mkdir()
    (folder / "第2P.info.json").write_text(
        json.dumps(
            {
                "id": "BV1xx411c7mD",
                "title": "第二讲",
                "webpage_url": "https://www.bilibili.com/video/BV1xx411c7mD?p=2",
                "duration": 1800,
                "uploader": "课程UP",
                "extractor_key": "BiliBili",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    result = importers.load(folder)
    item = result.items[0]
    assert item.platform_item_id == "BV1xx411c7mD-p2"
    assert "p=2" in item.url


def test_bilishelf_v1_folders(work_dir: Path) -> None:
    path = work_dir / "bilishelf-v1.json"
    path.write_text(
        json.dumps(
            {
                "videos": [
                    {
                        "id": 40,
                        "bvid": "BV1aa411c7mZ",
                        "title": "收藏夹里的视频",
                        "uploader": "UP",
                        "bvidUrl": "https://www.bilibili.com/video/BV1aa411c7mZ/",
                        "publishAt": 1795561200000,
                        "description": "原视频链接：https://example.com/x",
                    }
                ],
                "folders": [{"id": 44, "name": "测试"}],
                "folderItems": [{"folderId": 44, "videoId": 40}],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    result = importers.load(path)
    assert len(result.items) == 1
    item = result.items[0]
    assert item.title == "收藏夹里的视频"
    assert item.collection == "测试"
    assert item.url == "https://www.bilibili.com/video/BV1aa411c7mZ"
    assert item.published_at == 1795561200000
    assert item.content_type == "description"


def test_bilishelf_v1_pages_split(work_dir: Path) -> None:
    path = work_dir / "bilishelf-pages.json"
    path.write_text(
        json.dumps(
            {
                "videos": [
                    {
                        "id": 7,
                        "bvid": "BV1xx411c7mD",
                        "title": "网课",
                        "bvidUrl": "https://www.bilibili.com/video/BV1xx411c7mD",
                        "pages": [
                            {"part": "第一讲", "duration": 600},
                            {"part": "第二讲", "duration": 720},
                        ],
                    }
                ],
                "folders": [],
                "folderItems": [],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    result = importers.load(path)
    assert len(result.items) == 2
    first, second = result.items
    assert first.title.startswith("网课 - P1")
    assert first.url.endswith("?p=1")
    assert first.duration_sec == 600
    assert second.platform_item_id.endswith("-p2")


def test_zhihu_html_article(work_dir: Path) -> None:
    path = work_dir / "zhihu.html"
    path.write_text(
        """<!doctype html><html><head>
        <title>测试文章 - 知乎</title>
        <link rel="canonical" href="https://zhuanlan.zhihu.com/p/12345">
        <meta name="author" content="测试作者">
        </head><body><article>
        <h1>测试文章</h1>
        <div class="Post-RichText">
          <p>第一段内容。</p>
          <h2>小节标题</h2>
          <ul><li>要点一</li><li>要点二</li></ul>
          <pre><code>print(1)</code></pre>
        </div>
        </article></body></html>""",
        encoding="utf-8",
    )
    result = importers.load(path)
    assert len(result.items) == 1
    item = result.items[0]
    assert item.platform == "zhihu"
    assert item.title == "测试文章"
    assert item.author == "测试作者"
    assert item.platform_item_id == "article-12345"
    assert "## 小节标题" in item.content
    assert "- 要点一" in item.content
    assert "print(1)" in item.content
    assert item.content_type == "article"


def test_local_video_folder(work_dir: Path) -> None:
    folder = work_dir / "douyin"
    folder.mkdir()
    video = folder / "735123456789.mp4"
    video.write_bytes(b"fake video")
    (folder / "735123456789.json").write_text(
        json.dumps(
            {
                "aweme_id": "735123456789",
                "desc": "抖音测试标题",
                "share_url": "https://www.douyin.com/video/735123456789",
                "author": {"nickname": "测试作者"},
                "duration": 12000,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    result = importers.load(folder)
    assert len(result.items) == 1
    item = result.items[0]
    assert item.platform == "douyin"
    assert item.title == "抖音测试标题"
    assert item.author == "测试作者"
    assert item.duration_sec == 12
    assert item.media_path.endswith("735123456789.mp4")


def test_generic_json_contract(work_dir: Path) -> None:
    path = work_dir / "generic.json"
    path.write_text(
        json.dumps(
            {
                "platform": "bilibili",
                "source_tool": "BiliShelf",
                "items": [
                    {
                        "platform_item_id": "BV1cc411c7mI",
                        "url": "https://www.bilibili.com/video/BV1cc411c7mI",
                        "title": "契约格式条目",
                        "author": "作者",
                        "duration_sec": 600,
                        "collection": "测试",
                        "content": "字幕文本",
                        "content_type": "subtitle",
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    result = importers.load(path)
    assert len(result.items) == 1
    item = result.items[0]
    assert item.platform == "bilibili"
    assert item.content_type == "subtitle"
    assert item.duration_sec == 600


def test_unknown_file_type_is_warned(work_dir: Path) -> None:
    path = work_dir / "x.pdf"
    path.write_text("x", encoding="utf-8")
    result = importers.load(path)
    assert result.items == []
    assert result.warnings
