from __future__ import annotations

from pathlib import Path

import pytest

from infosort import config


def test_data_root_uses_env(monkeypatch: pytest.MonkeyPatch, work_dir: Path) -> None:
    target = work_dir / "data-env"
    monkeypatch.setenv("INFOSORT_DATA_ROOT", str(target))
    assert config.data_root() == target
    assert target.exists()


def test_data_root_explicit_unwritable_raises(
    monkeypatch: pytest.MonkeyPatch, work_dir: Path
) -> None:
    blocker = work_dir / "blocker"
    blocker.write_text("x", encoding="utf-8")
    monkeypatch.setenv("INFOSORT_DATA_ROOT", str(blocker))
    with pytest.raises(RuntimeError):
        config.data_root()


def test_data_root_falls_back_when_default_unwritable(
    monkeypatch: pytest.MonkeyPatch, work_dir: Path
) -> None:
    monkeypatch.delenv("INFOSORT_DATA_ROOT", raising=False)
    blocked = work_dir / "blocked-local"
    blocked.write_text("x", encoding="utf-8")
    monkeypatch.setenv("LOCALAPPDATA", str(blocked))
    monkeypatch.setenv("USERPROFILE", str(work_dir / "home"))
    root = config.data_root()
    assert root.exists()
    assert root != blocked
