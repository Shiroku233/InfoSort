"""路由注册。"""

from . import files, imports, items, notes, runs, settings, tasks

ROUTERS = (
    items.router,
    imports.router,
    runs.router,
    notes.router,
    settings.router,
    tasks.router,
    files.router,
)

__all__ = ["ROUTERS"]
