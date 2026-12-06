"""一键安装组件：下载、解压、Ollama 拉取与任务进度（全部离线 mock）。"""

from __future__ import annotations

import shutil
import time
import zipfile
from pathlib import Path

import pytest

from infosort import installer, tasks


def _noop(_message: str, _percent: int | None = None) -> None:
    return None


def test_start_rejects_unknown_component() -> None:
    with pytest.raises(installer.InstallError):
        installer.start("nope")


def test_start_whisper_requires_engine(monkeypatch) -> None:
    monkeypatch.setattr(installer.asr, "available", lambda: False)
    with pytest.raises(installer.InstallError):
        installer.start("whisper")


def test_start_ollama_model_requires_running(monkeypatch) -> None:
    monkeypatch.setattr(installer, "ollama_running", lambda: False)
    with pytest.raises(installer.InstallError):
        installer.start("ollama-model")


def test_start_runs_progress_task(monkeypatch) -> None:
    def handler(report):  # type: ignore[no-untyped-def]
        report("半程", 50)
        return {"component": "yt-dlp"}

    monkeypatch.setitem(installer._HANDLERS, "yt-dlp", handler)
    try:
        task = installer.start("yt-dlp")
        current = tasks.get(task["id"])
        deadline = time.time() + 5
        while time.time() < deadline and current and current["status"] == "running":
            time.sleep(0.02)
            current = tasks.get(task["id"])
        assert current is not None
        assert current["status"] == "done"
        assert current["progress"] == 100
    finally:
        installer._set_busy(False)


def test_install_ytdlp_writes_executable(work_dir: Path, monkeypatch) -> None:
    monkeypatch.setattr(installer, "tools_dir", lambda: work_dir / "tools")
    monkeypatch.setattr(installer, "_ytdlp_sha", lambda report: None)

    def fake_download(url, target, report, label, *, expected_sha256=None):  # type: ignore[no-untyped-def]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"MZ" + b"0" * 1_100_000)
        report("下载完成", 100)

    monkeypatch.setattr(installer, "_download", fake_download)
    result = installer.install_ytdlp(_noop)
    assert Path(result["path"]).is_file()
    assert Path(result["path"]).stat().st_size > 1_000_000


def test_install_ffmpeg_extracts_binaries(work_dir: Path, monkeypatch) -> None:
    archive = work_dir / "ffmpeg.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        for name in ("ffmpeg.exe", "ffprobe.exe"):
            bundle.writestr(f"ffmpeg-9.1-essentials_build/bin/{name}", b"MZ" + b"0" * 1_000_100)

    monkeypatch.setattr(installer, "data_root", lambda: work_dir)
    monkeypatch.setattr(installer, "tools_dir", lambda: work_dir / "tools")

    def fake_download(url, target, report, label, *, expected_sha256=None, percent_cap=100):  # type: ignore[no-untyped-def]
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(archive, target)

    monkeypatch.setattr(installer, "_download", fake_download)
    result = installer.install_ffmpeg(_noop)
    assert (work_dir / "tools" / "ffmpeg.exe").is_file()
    assert (work_dir / "tools" / "ffprobe.exe").is_file()
    assert result["component"] == "ffmpeg"


class _FakeResponse:
    def raise_for_status(self) -> None:
        return None

    def iter_lines(self):
        yield '{"status": "pulling manifest"}'
        yield '{"status": "pulling model", "total": 1000, "completed": 500}'
        yield '{"status": "success"}'


class _FakeStream:
    def __enter__(self) -> _FakeResponse:
        return _FakeResponse()

    def __exit__(self, *exc: object) -> bool:
        return False


def test_install_ollama_model_streams_progress(monkeypatch) -> None:
    tags = [[], ["qwen2.5:7b"]]
    monkeypatch.setattr(installer, "ollama_running", lambda: True)
    monkeypatch.setattr(installer, "t1_model", lambda: "qwen2.5:7b")
    monkeypatch.setattr(installer, "_tags", lambda: tags.pop(0) if tags else ["qwen2.5:7b"])
    monkeypatch.setattr(installer.httpx, "stream", lambda *args, **kwargs: _FakeStream())

    seen: list[tuple[str, int | None]] = []
    result = installer.install_ollama_model(
        lambda message, percent=None: seen.append((message, percent))
    )
    assert result == {"component": "ollama-model", "model": "qwen2.5:7b"}
    assert any("pulling model" in message for message, _ in seen)
    assert seen[-1][1] == 100


def test_install_ollama_skips_when_running(monkeypatch) -> None:
    monkeypatch.setattr(installer, "ollama_running", lambda: True)
    monkeypatch.setattr(installer, "ollama_executable", lambda: "C:/fake/ollama.exe")
    result = installer.install_ollama(_noop)
    assert result["component"] == "ollama"
    assert result["path"].endswith("ollama.exe")


def test_install_ollama_model_skips_installed(monkeypatch) -> None:
    monkeypatch.setattr(installer, "ollama_running", lambda: True)
    monkeypatch.setattr(installer, "t1_model", lambda: "qwen2.5:7b")
    monkeypatch.setattr(installer, "_tags", lambda: ["qwen2.5:7b"])
    result = installer.install_ollama_model(_noop)
    assert result["model"] == "qwen2.5:7b"
