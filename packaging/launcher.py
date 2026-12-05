"""PyInstaller 入口：双击起本地服务并打开浏览器；带参数时等同 `infosort <args>`。"""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

from infosort.cli import main

URL = "http://127.0.0.1:8765"

CHROME_PATHS = (
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
)


def _find_chrome() -> str | None:
    for path in CHROME_PATHS:
        if Path(path).exists():
            return path
    local = os.environ.get("LOCALAPPDATA")
    if local:
        candidate = Path(local) / "Google" / "Chrome" / "Application" / "chrome.exe"
        if candidate.exists():
            return str(candidate)
    return None


def _is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:  # noqa: BLE001
        return False


def _open(url: str) -> None:
    """优先 Chrome（插件在那边）；没有 Chrome 再走系统默认浏览器。"""
    chrome = _find_chrome()
    try:
        if chrome:
            subprocess.Popen([chrome, url])
        elif _is_admin():
            subprocess.Popen(["explorer.exe", url])
        else:
            webbrowser.open(url)
    except Exception as exc:  # noqa: BLE001 - 打不开浏览器不影响服务
        print(f"打不开浏览器：{exc}，请手动访问 {url}", file=sys.stderr)


def _server_running(url: str) -> bool:
    try:
        with urllib.request.urlopen(f"{url}/api/health", timeout=1.5) as response:
            return response.status == 200
    except Exception:  # noqa: BLE001
        return False


def _open_browser_later(url: str = URL) -> None:
    def run() -> None:
        time.sleep(1.5)
        _open(url)

    threading.Thread(target=run, daemon=True).start()


if __name__ == "__main__":
    args = sys.argv[1:]
    if not args:
        if _server_running(URL):
            # 已有实例：不要再起一个端口冲突的服务，直接打开页面
            _open(URL)
            sys.exit(0)
        args = ["serve"]
        _open_browser_later()
    sys.exit(main(args))
