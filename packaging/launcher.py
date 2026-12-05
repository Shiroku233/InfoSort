"""PyInstaller 入口：双击起本地服务并打开浏览器；带参数时等同 `infosort <args>`。"""

from __future__ import annotations

import ctypes
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser

from infosort.cli import main

URL = "http://127.0.0.1:8765"


def _is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:  # noqa: BLE001
        return False


def _open(url: str) -> None:
    """以管理员运行时，避免用提权浏览器打开（会触发 Edge 的权限提示）。"""
    try:
        if _is_admin():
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
