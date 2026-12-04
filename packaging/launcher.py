"""PyInstaller 入口：双击直接起本地服务并打开浏览器；带参数时等同 `infosort <args>`。"""

from __future__ import annotations

import sys
import threading
import time
import webbrowser

from infosort.cli import main


def _open_browser_later(url: str = "http://127.0.0.1:8765") -> None:
    def run() -> None:
        time.sleep(1.5)
        try:
            webbrowser.open(url)
        except Exception as exc:  # noqa: BLE001 - 打不开浏览器不影响服务
            print(f"打不开浏览器：{exc}，请手动访问 {url}", file=sys.stderr)

    threading.Thread(target=run, daemon=True).start()


if __name__ == "__main__":
    args = sys.argv[1:]
    if not args:
        args = ["serve"]
        _open_browser_later()
    sys.exit(main(args))
