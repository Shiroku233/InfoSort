from __future__ import annotations

import pytest

from infosort import importers, log, maintenance
from infosort.cli import main
from infosort.db import Db
from infosort.ingest import ingest
from infosort.service import execute_run


def _prepare(data_root, bili_json) -> None:
    db = Db(data_root / "infosort.db")
    try:
        ingest(db, importers.load(bili_json), bili_json)
    finally:
        db.close()


def test_backup_and_prune(work_dir, bili_json) -> None:
    data = work_dir / "data"
    _prepare(data, bili_json)
    backups = data / "backups"
    first = maintenance.backup_database(
        data / "infosort.db", backups, keep=2, stamp="20260101-000001"
    )
    assert first.exists()
    with Db(first) as copy:
        assert copy.conn.execute("SELECT COUNT(*) n FROM items").fetchone()["n"] == 2

    for stamp in ("20260101-000002", "20260101-000003", "20260101-000004"):
        maintenance.backup_database(data / "infosort.db", backups, keep=2, stamp=stamp)
    remaining = sorted(path.name for path in backups.glob("infosort-*.db"))
    assert remaining == ["infosort-20260101-000003.db", "infosort-20260101-000004.db"]


def test_backup_missing_db(work_dir) -> None:
    with pytest.raises(FileNotFoundError):
        maintenance.backup_database(work_dir / "nope.db", work_dir / "backups")


def test_doctor_checks_pass(work_dir, bili_json) -> None:
    data = work_dir / "data"
    _prepare(data, bili_json)
    checks = maintenance.run_checks(data)
    status = {check.name: check.status for check in checks}
    assert status["Python"] == "ok"
    assert status["SQLite / FTS5"] == "ok"
    assert status["模板"] == "ok"
    assert status["输出目录可写"] == "ok"
    assert maintenance.exit_code(checks) == 0


def test_cli_doctor_and_backup(work_dir, bili_json, capsys) -> None:
    data = work_dir / "data"
    _prepare(data, bili_json)
    assert main(["--data-root", str(data), "doctor"]) == 0
    assert "自检通过" in capsys.readouterr().out
    assert main(["--data-root", str(data), "backup", "--keep", "3"]) == 0
    assert "已备份" in capsys.readouterr().out
    assert list((data / "backups").glob("infosort-*.db"))


def test_logging_writes_file(work_dir) -> None:
    logger = log.setup(work_dir / "data", force=True)
    logger.info("import created=%d skipped=%d", 3, 1)
    text = (work_dir / "data" / "logs" / "infosort.log").read_text(encoding="utf-8")
    assert "import created=3 skipped=1" in text


def test_log_redacts_url_and_truncates() -> None:
    assert (
        log.redact_url("https://www.bilibili.com/video/BV1xx?spm_id_from=1&vd_source=x#reply")
        == "https://www.bilibili.com/video/BV1xx"
    )
    assert log.redact_url("no-url") == ""
    assert len(log.safe("a\n" * 500)) <= 200


def test_service_log_has_no_body(work_dir, bili_json) -> None:
    data = work_dir / "data"
    _prepare(data, bili_json)
    log.setup(data, force=True)
    db = Db(data / "infosort.db")
    try:
        execute_run(db, db.list_items(), style="brief", out_root=work_dir / "out", confirmed=True)
    finally:
        db.close()
    text = (data / "logs" / "infosort.log").read_text(encoding="utf-8")
    assert "run.ok" in text
    assert "收藏不是仓库" not in text
