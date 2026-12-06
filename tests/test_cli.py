from __future__ import annotations

import json
from pathlib import Path

from infosort.cli import main
from infosort.db import Db


def test_cli_collections_and_status_selection(data_root: Path, bili_json: Path, capsys) -> None:
    assert main(["--data-root", str(data_root), "import", str(bili_json)]) == 0
    assert main(["--data-root", str(data_root), "collections"]) == 0
    assert "信息管理" in capsys.readouterr().out
    rc = main(
        [
            "--data-root",
            str(data_root),
            "summarize",
            "--status",
            "needs_text",
            "--limit",
            "1",
            "--style",
            "brief",
            "--out",
            str(data_root / "out"),
        ]
    )
    assert rc == 0


def test_cli_import_and_summarize_standard(data_root: Path, bili_json: Path) -> None:
    assert main(["--data-root", str(data_root), "import", str(bili_json)]) == 0
    with Db(data_root / "infosort.db") as db:
        item = db.list_items()[0]
    out = data_root / "out"
    rc = main(
        [
            "--data-root",
            str(data_root),
            "summarize",
            "--ids",
            item["id"],
            "--style",
            "standard",
            "--out",
            str(out),
        ]
    )
    assert rc == 0
    files = list(out.rglob("*.md"))
    assert len(files) == 1
    text = files[0].read_text(encoding="utf-8")
    assert "## 核心要点" in text
    assert "infosort_id:" in text


def test_cli_digest(data_root: Path, ytdlp_dir: Path) -> None:
    assert main(["--data-root", str(data_root), "import", str(ytdlp_dir)]) == 0
    with Db(data_root / "infosort.db") as db:
        ids = [row["id"] for row in db.list_items(limit=5)]
    out = data_root / "out"
    rc = main(
        [
            "--data-root",
            str(data_root),
            "summarize",
            "--ids",
            *ids,
            "--style",
            "digest",
            "--theme",
            "测试主题",
            "--out",
            str(out),
        ]
    )
    assert rc == 0
    files = list(out.rglob("*.md"))
    assert len(files) == 1
    assert "测试主题" in files[0].read_text(encoding="utf-8")


def test_cli_blocks_over_limit(data_root: Path, work_dir: Path) -> None:
    payload = {
        "platform": "bilibili",
        "items": [
            {
                "platform_item_id": f"BV{i:010d}",
                "url": f"https://www.bilibili.com/video/BV{i:010d}",
                "title": f"条目 {i}",
                "duration_sec": 60,
            }
            for i in range(25)
        ],
    }
    path = work_dir / "many.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    assert main(["--data-root", str(data_root), "import", str(path)]) == 0
    with Db(data_root / "infosort.db") as db:
        ids = [row["id"] for row in db.list_items(limit=30)]
    assert len(ids) == 25
    rc = main(["--data-root", str(data_root), "summarize", "--ids", *ids])
    assert rc == 2
    output = data_root / "output"
    assert not output.exists() or not list(output.rglob("*.md"))


def test_cli_dry_run(data_root: Path, bili_json: Path) -> None:
    assert main(["--data-root", str(data_root), "import", str(bili_json)]) == 0
    with Db(data_root / "infosort.db") as db:
        item = db.list_items()[0]
    rc = main(["--data-root", str(data_root), "summarize", "--ids", item["id"], "--dry-run"])
    assert rc == 0
    assert not (data_root / "output").exists()
