"""本地 Web API（只绑 127.0.0.1、单用户、无登录）。

按职责拆成路由模块：

- ``routers/items``    库：列表 / 详情 / 收藏夹 / 统计
- ``routers/imports``  导入：路径、上传、预览
- ``routers/runs``     估算与批量生成
- ``routers/notes``    初稿 / 精修稿 / 导出 / 追问
- ``routers/settings`` 设置 / AI 接口 / 工具自检
- ``routers/tasks``    后台任务（ASR / 抽帧 / 精修）
- ``routers/files``    输出目录里的图片
"""

from .app import create_app

__all__ = ["create_app"]
