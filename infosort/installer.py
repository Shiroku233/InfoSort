"""一键安装可选组件：yt-dlp、ffmpeg、Whisper 模型、Ollama 与 Ollama 模型。

只从固定官方地址下载；全部在后台任务里执行，通过 report(message, percent) 回报进度。
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import zipfile
from collections.abc import Callable
from pathlib import Path

import httpx

from . import asr, tasks
from .config import asr_dir, data_root, ollama_url, t1_model, tools_dir
from .log import get_logger, safe

logger = get_logger()

Progress = Callable[[str, int | None], None]

CHUNK = 1 << 18
TIMEOUT = httpx.Timeout(connect=20.0, read=120.0, write=30.0, pool=20.0)
PULL_TIMEOUT = httpx.Timeout(connect=20.0, read=600.0, write=30.0, pool=20.0)

YTDLP_URL = "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe"
YTDLP_SUMS = "https://github.com/yt-dlp/yt-dlp/releases/latest/download/SHA2-256SUMS"
# 用 yt-dlp 维护的 FFmpeg-Builds（GPL）：比 gyan.dev 在国内快很多
FFMPEG_URL = (
    "https://github.com/yt-dlp/FFmpeg-Builds/releases/latest/download/"
    "ffmpeg-master-latest-win64-gpl.zip"
)
OLLAMA_SETUP_URL = "https://github.com/ollama/ollama/releases/latest/download/OllamaSetup.exe"

MODELSCOPE_API = "https://modelscope.cn/api/v1/models/{repo}/repo/files?Revision=master"
MODELSCOPE_FILE = "https://modelscope.cn/models/{repo}/resolve/master/{name}"
WHISPER_REPOS = {"medium": "Systran/faster-whisper-medium"}

TITLES = {
    "yt-dlp": "安装 yt-dlp",
    "ffmpeg": "安装 ffmpeg",
    "whisper": "下载语音模型",
    "ollama": "安装 / 启动 Ollama",
    "ollama-model": "下载 Ollama 模型",
}


class InstallError(RuntimeError):
    """安装失败：消息可以直接展示给用户。"""


_INSTALL_LOCK = threading.Lock()
_BUSY = False


def start(component: str) -> dict:
    """校验并启动一个安装任务，返回任务信息（给前端轮询）。"""
    global _BUSY
    handler = _HANDLERS.get(component)
    if handler is None:
        raise InstallError(f"未知组件：{component}")
    if component == "whisper" and not asr.available():
        raise InstallError("当前版本未内置 faster-whisper：源码运行请先执行 uv sync --extra asr")
    if component == "ollama-model" and not ollama_running():
        raise InstallError("Ollama 未运行：请先安装或启动 Ollama")

    with _INSTALL_LOCK:
        if _BUSY:
            raise InstallError("已有安装任务在进行，请等它完成")
        _BUSY = True

    def runner(report: Progress) -> dict:
        try:
            return handler(report)
        finally:
            _set_busy(False)

    try:
        return tasks.submit_with_progress(
            "install", component, runner, title=TITLES.get(component, component)
        )
    except Exception:
        _set_busy(False)
        raise


def _set_busy(value: bool) -> None:
    global _BUSY
    with _INSTALL_LOCK:
        _BUSY = value


# -- 下载工具 -----------------------------------------------------------------
def _mb(value: int | float | None) -> str:
    return f"{(value or 0) / 1e6:.0f} MB"


def _pct(done: int, total: int) -> int | None:
    return int(done * 100 / total) if total else None


def _download(
    url: str,
    target: Path,
    report: Progress,
    label: str,
    *,
    expected_sha256: str | None = None,
    done_before: int = 0,
    total_hint: int = 0,
    attempts: int = 4,
    percent_cap: int = 100,
) -> None:
    """下载到 target；中断后保留 .part，下次用 Range 续传。

    done_before/total_hint 用于「一个模型拆成多个文件」时展示总进度。
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(target.name + ".part")
    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        offset = temp.stat().st_size if temp.exists() else 0
        headers = {"Range": f"bytes={offset}-"} if offset else None
        try:
            with httpx.stream(
                "GET", url, headers=headers, follow_redirects=True, timeout=TIMEOUT
            ) as response:
                if offset and response.status_code == 200:
                    # 服务器不支持 Range：从头来
                    temp.unlink(missing_ok=True)
                    offset = 0
                if offset and response.status_code == 416:
                    temp.unlink(missing_ok=True)
                    offset = 0
                    raise httpx.HTTPStatusError(
                        "range not satisfiable", request=response.request, response=response
                    )
                response.raise_for_status()
                remaining = int(response.headers.get("content-length") or 0)
                file_total = offset + remaining
                done = offset
                with temp.open("ab" if offset else "wb") as handle:
                    for chunk in response.iter_bytes(CHUNK):
                        if not chunk:
                            continue
                        handle.write(chunk)
                        done += len(chunk)
                        overall = done_before + done
                        display_total = total_hint or file_total
                        text = f"{label}：{_mb(overall)}"
                        if display_total:
                            text += f" / {_mb(display_total)}"
                        percent = _pct(overall, display_total)
                        if percent is not None:
                            percent = min(percent, percent_cap)
                        report(text, percent)
                if remaining and done != file_total:
                    raise InstallError(
                        f"{label} 不完整（{_mb(done - offset)} / {_mb(remaining)}），准备重试"
                    )
            if expected_sha256:
                digest = hashlib.sha256()
                with temp.open("rb") as handle:
                    for chunk in iter(lambda: handle.read(CHUNK), b""):
                        digest.update(chunk)
                if digest.hexdigest() != expected_sha256:
                    temp.unlink(missing_ok=True)
                    raise InstallError(f"{label} 校验失败，已删除下载文件；请重试")
            temp.replace(target)
            return
        except Exception as exc:  # noqa: BLE001 - 重试后仍失败再抛出
            last_error = exc
            if attempt >= attempts:
                break
            report(f"{label} 中断，{attempt}/{attempts - 1} 次重试…", None)
            time.sleep(min(2 * attempt, 8))
    temp.unlink(missing_ok=True)
    raise InstallError(f"{label} 失败：{last_error}") from last_error


def _ytdlp_sha(report: Progress) -> str | None:
    try:
        text = httpx.get(YTDLP_SUMS, follow_redirects=True, timeout=30).text
    except Exception:  # noqa: BLE001 - 校验文件拿不到时仍允许安装
        report("没取到 yt-dlp 校验文件，跳过校验", None)
        return None
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].lstrip("*") == "yt-dlp.exe":
            return parts[0]
    report("校验文件里没有 yt-dlp.exe，跳过校验", None)
    return None


def install_ytdlp(report: Progress) -> dict:
    if sys.platform != "win32":
        raise InstallError("一键安装目前只支持 Windows")
    target = tools_dir() / "yt-dlp.exe"
    report("获取 yt-dlp 校验值…", 0)
    digest = _ytdlp_sha(report)
    _download(YTDLP_URL, target, report, "下载 yt-dlp", expected_sha256=digest)
    if target.stat().st_size < 1_000_000:
        target.unlink(missing_ok=True)
        raise InstallError("下载到的 yt-dlp.exe 不完整，请重试")
    report("yt-dlp 安装完成", 100)
    return {"component": "yt-dlp", "path": str(target)}


def install_ffmpeg(report: Progress) -> dict:
    if sys.platform != "win32":
        raise InstallError("一键安装目前只支持 Windows")
    archive_path = data_root() / "tmp" / "install" / "ffmpeg.zip"
    _download(FFMPEG_URL, archive_path, report, "下载 ffmpeg", percent_cap=90)
    report("解压 ffmpeg…", 95)
    target_dir = tools_dir()
    target_dir.mkdir(parents=True, exist_ok=True)
    try:
        with zipfile.ZipFile(archive_path) as archive:
            for name in ("ffmpeg.exe", "ffprobe.exe"):
                member = next(
                    (
                        item
                        for item in archive.namelist()
                        if item.lower().replace("\\", "/").endswith("/bin/" + name)
                    ),
                    None,
                )
                if member is None:
                    raise InstallError(f"ffmpeg 压缩包里没找到 {name}")
                target = target_dir / name
                with archive.open(member) as source, target.open("wb") as destination:
                    shutil.copyfileobj(source, destination)
                if target.stat().st_size < 1_000_000:
                    raise InstallError(f"{name} 解压后不完整，请重试")
    finally:
        archive_path.unlink(missing_ok=True)
    report("ffmpeg 安装完成", 100)
    return {"component": "ffmpeg", "path": str(target_dir)}


def _modelscope_files(repo: str) -> list[dict]:
    try:
        response = httpx.get(MODELSCOPE_API.format(repo=repo), timeout=30)
        response.raise_for_status()
        raw = response.json()["Data"]["Files"]
    except Exception as exc:  # noqa: BLE001
        raise InstallError(f"获取模型文件列表失败：{exc}") from exc
    files = [
        {"name": item["Name"], "size": int(item.get("Size") or 0)}
        for item in raw
        if str(item.get("Name", "")).endswith((".bin", ".json", ".txt"))
    ]
    if not files:
        raise InstallError("ModelScope 上没有找到可下载的模型文件")
    return files


def _whisper_target() -> Path:
    """优先用 INFOSORT_ASR_MODEL 指定的绝对路径，否则用数据目录下的 models/whisper/medium。"""
    configured = os.environ.get("INFOSORT_ASR_MODEL", "").strip()
    if configured and Path(configured).is_absolute():
        return Path(configured)
    return asr_dir() / "medium"


def install_whisper(report: Progress) -> dict:
    if not asr.available():
        raise InstallError("当前版本未内置 faster-whisper：源码运行请先执行 uv sync --extra asr")
    repo = WHISPER_REPOS["medium"]
    report("获取语音模型文件列表…", 0)
    files = _modelscope_files(repo)
    target = _whisper_target()
    target.mkdir(parents=True, exist_ok=True)
    total = sum(item["size"] for item in files)
    done = 0
    for item in files:
        destination = target / item["name"]
        if destination.is_file() and destination.stat().st_size == item["size"]:
            done += item["size"]
            continue
        _download(
            MODELSCOPE_FILE.format(repo=repo, name=item["name"]),
            destination,
            report,
            f"下载 {item['name']}",
            done_before=done,
            total_hint=total,
        )
        done += item["size"]
    if not (target / "model.bin").is_file():
        raise InstallError("语音模型缺少 model.bin，请重试")
    report("语音模型安装完成", 100)
    return {"component": "whisper", "path": str(target)}


# -- Ollama -------------------------------------------------------------------
def ollama_executable() -> str | None:
    override = os.environ.get("INFOSORT_OLLAMA_EXE", "").strip()
    if override:
        candidate = Path(override).expanduser()
        if candidate.is_file():
            return str(candidate)
    found = shutil.which("ollama")
    if found:
        return found
    local = os.environ.get("LOCALAPPDATA")
    candidates = [Path.home() / "AppData" / "Local" / "Programs" / "Ollama" / "ollama.exe"]
    if local:
        candidates.insert(0, Path(local) / "Programs" / "Ollama" / "ollama.exe")
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return None


def _tags() -> list[str] | None:
    try:
        response = httpx.get(f"{ollama_url()}/api/tags", timeout=2.0)
        if response.status_code != 200:
            return None
        return [str(item.get("name", "")) for item in response.json().get("models", [])]
    except Exception:  # noqa: BLE001
        return None


def ollama_running() -> bool:
    return _tags() is not None


def _has_model(names: list[str] | None, model: str) -> bool:
    if not names:
        return False
    for name in names:
        if name == model:
            return True
        if ":" not in model and name.split(":")[0] == model:
            return True
    return False


def _start_ollama(executable: str) -> None:
    flags = 0
    if sys.platform == "win32":
        flags = getattr(subprocess, "DETACHED_PROCESS", 0x00000008) | getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200
        )
    subprocess.Popen(
        [executable, "serve"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=flags,
        close_fds=True,
    )


def _wait_tags(report: Progress, seconds: int) -> bool:
    for _ in range(seconds):
        if ollama_running():
            return True
        report("等待 Ollama 启动…", None)
        time.sleep(1)
    return ollama_running()


def install_ollama(report: Progress) -> dict:
    if ollama_running():
        report("Ollama 已在运行", 100)
        return {"component": "ollama", "path": ollama_executable() or ""}

    executable = ollama_executable()
    if executable:
        report("启动 Ollama…", 10)
        _start_ollama(executable)
        if _wait_tags(report, 60):
            report("Ollama 已启动", 100)
            return {"component": "ollama", "path": executable}
        raise InstallError("找到了 ollama.exe 但没能启动，请手动运行 `ollama serve`")

    if sys.platform != "win32":
        raise InstallError("一键安装目前只支持 Windows")

    report("下载 Ollama 安装包（约 2 GB）…", 0)
    setup = data_root() / "tmp" / "install" / "OllamaSetup.exe"
    _download(OLLAMA_SETUP_URL, setup, report, "下载 Ollama 安装包", percent_cap=90)
    report("静默安装 Ollama…", 95)
    try:
        result = subprocess.run(
            [str(setup), "/VERYSILENT", "/NORESTART", "/SUPPRESSMSGBOXES"],
            timeout=900,
            check=False,
        )
    finally:
        setup.unlink(missing_ok=True)
    if result.returncode != 0:
        raise InstallError(
            f"Ollama 安装包返回错误码 {result.returncode}；请从 https://ollama.com/download 手动安装"
        )

    executable = ollama_executable()
    if not executable:
        raise InstallError("Ollama 安装完成但没找到 ollama.exe，请重启 InfoSort 后再试")
    if not ollama_running():
        _start_ollama(executable)
    if not _wait_tags(report, 120):
        raise InstallError("Ollama 安装完成但服务没起来，请手动运行 `ollama serve`")
    report("Ollama 安装完成", 100)
    return {"component": "ollama", "path": executable}


def install_ollama_model(report: Progress) -> dict:
    if not ollama_running():
        raise InstallError("Ollama 未运行：请先安装或启动 Ollama")
    model = t1_model()
    if _has_model(_tags(), model):
        report(f"{model} 已安装", 100)
        return {"component": "ollama-model", "model": model}

    report(f"开始下载 {model}…", 0)
    try:
        with httpx.stream(
            "POST",
            f"{ollama_url()}/api/pull",
            json={"model": model, "stream": True},
            timeout=PULL_TIMEOUT,
        ) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if not line.strip():
                    continue
                event = json.loads(line)
                if event.get("error"):
                    raise InstallError(f"下载模型失败：{event['error']}")
                status = str(event.get("status") or "下载中")
                total = int(event.get("total") or 0)
                completed = int(event.get("completed") or 0)
                if total:
                    report(f"{status}：{_mb(completed)} / {_mb(total)}", _pct(completed, total))
                else:
                    report(status, None)
    except InstallError:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.warning("install.ollama_model failed: %s", safe(str(exc)))
        raise InstallError(f"下载模型失败：{exc}") from exc

    if not _has_model(_tags(), model):
        raise InstallError(f"下载结束但模型列表里没有 {model}")
    report(f"{model} 下载完成", 100)
    return {"component": "ollama-model", "model": model}


_HANDLERS: dict[str, Callable[[Progress], dict]] = {
    "yt-dlp": install_ytdlp,
    "ffmpeg": install_ffmpeg,
    "whisper": install_whisper,
    "ollama": install_ollama,
    "ollama-model": install_ollama_model,
}
