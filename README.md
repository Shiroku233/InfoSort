# InfoSort

> 把已收藏的视频 / 文章，变成可编辑、可检索、可自学的 Markdown 笔记。
>
> 本地运行：不上传、不登录平台、不抓取；只处理你自己导出的文件。

---

## 0. 快速开始

### 方式 A：拿到打包版（最省事）

如果你下载的是 `InfoSort.zip`：解压 → 双击 `InfoSort.exe`。
Chrome 会自动打开 `http://127.0.0.1:8765`，不需要装 Python/Node。

> 打包版会内置前端和运行环境；补文字/截画面仍需要本机的 yt-dlp + ffmpeg（设置页会检测并给命令）。

### 方式 B：从 GitHub 源码运行

**前置**（只装一次）：

| 需要 | 说明 |
|---|---|
| Windows 10/11 | |
| [uv](https://docs.astral.sh/uv/getting-started/installation/) | 管理 Python 3.12，命令：`winget install astral-sh.uv` |
| [Node.js 20+](https://nodejs.org/) | 构建网页界面，命令：`winget install OpenJS.NodeJS.LTS` |
| Chrome | 运行界面 + 装导出插件 |

```powershell
git clone <仓库地址> InfoSort
cd InfoSort
.\quickstart.bat
```

`quickstart.bat` 会：

1. 检查 `uv` / `npm` 是否存在（**不会替你安装环境**，缺了会告诉你怎么装）；
2. `uv sync` 安装 Python 依赖；
3. `npm install` + `npm run build` 构建前端；
4. 启动服务，并用 Chrome 打开页面。

首次构建约 1–3 分钟；之后再次运行会跳过已装的依赖。

**手动命令（等价）：**

```powershell
uv sync
cd frontend
npm install
npm run build
cd ..
uv run python -m infosort serve
```

需要无字幕视频转写时：

```powershell
uv sync --extra asr
uv run python scripts/download_whisper.py
```

> 前端没构建时，打开 `8765` 只会看到一段 JSON 提示；按上面 `npm run build` 即可。
> 设置页「准备检查」会列出 yt-dlp / ffmpeg / 语音模型 / Ollama / AI 接口的状态和安装命令。

---

## 1. 准备导出插件（导入来源）

InfoSort 不采集内容。先用浏览器插件把收藏**导出成本地文件**，再交给 InfoSort。

| 用途 | 工具 | 产出 |
|---|---|---|
| B 站收藏夹 | **BiliShelf**（Chrome 插件） | `.json` 或 `.csv`（含收藏夹名） |
| 知乎 / 网页文章 | **MarkDownload**（Chrome 插件） | `.md`（标题、正文、来源链接） |
| 单条视频（进阶） | **yt-dlp**（命令行） | 含 `info.json` + 字幕的文件夹 |

### 1.1 安装

1. 打开 Chrome → Chrome 应用商店；
2. 搜索 **BiliShelf** 和 **MarkDownload**，添加到 Chrome；
3. 把图标固定到工具栏。

> 用 Edge 也可以，但需要允许安装 Chrome 商店扩展；InfoSort 启动时优先使用 Chrome。

### 1.2 导出 B 站收藏夹

1. 在 Chrome 登录 B 站，打开收藏夹页面；
2. 点 **BiliShelf** 图标 → **Export / 导出** → 选 **JSON**（推荐）或 CSV；
3. 保存到固定目录，例如 `E:\Exports\bilibili\`。

### 1.3 保存知乎 / 网页文章

1. 打开文章 → 点 **MarkDownload**；
2. **Download Markdown**；
3. 保存到固定目录，例如 `E:\Exports\zhihu\`。

### 1.4 导入 InfoSort

1. 打开 InfoSort → 顶部 **导入**；
2. 任选：
   - **拖拽**：把 `.json/.csv/.md/.zip` 拖进虚线框（可多选）；
   - **选择文件夹**：选整个导出目录（适合大文件夹）；
   - **粘贴路径 → 预览**：列出全部条目，可勾选后只导入选中的；
3. 导入后自动给缺文字条目排队转写；超过 90 分钟的视频会跳过。

---

## 2. 各平台批量获取（按难度）

| 平台 | 推荐方式 | 难度 |
|---|---|---|
| B 站收藏夹 | BiliShelf 导出 JSON/CSV | 低 |
| 知乎收藏夹 | MarkDownload「下载所有标签页」 | 低 |
| 抖音喜欢/收藏 | 开源下载器下载到本地（如 DouyinDownloader） | 中 |
| 小红书 | 逐篇 MarkDownload；批量不可靠 | 高 |

**知乎批量：** 打开收藏夹并滚到底 → Ctrl 多选打开文章（一次 10–30 个）→ 任意页右键 → MarkDownload → **Download All Tabs as Markdown** → 把文件夹拖进 InfoSort。

**抖音：** 用 DouyinDownloader 下载到 `E:\Exports\douyin`；InfoSort 支持「mp4 + 同名 JSON」目录，自动读标题/作者/时长，直接本地转写/抽帧，不再重复下载。只处理自己账号、自己可见的内容。

**小红书：** 网页可打开的单篇用 MarkDownload；多图/登录/风控限制多，暂不做专用抓取。

> 共同原则：不登录平台、不存 cookie、不后台抓取；批量获取由你在浏览器/本地工具完成。

---

## 3. 每天怎么用

三个主页面：**导入 / 库 / 运行**。

1. **导入**：见上；
2. **库**：搜索、筛选、勾选；每行可补文字、截取关键画面；
3. **运行**：
   - 选模板（简明 / 标准 / 汇总）；
   - 可选「加关键画面」（默认无，较慢）；
   - 可选「本地模型」（默认开；Ollama 不可用时自动降级为抽取式）；
   - 点 **生成初稿**；
4. **AI 精修**（可选）：
   - 右下角 ⚙ → AI 接口：Base URL / 模型 / API Key；
   - 初稿卡片点 **AI 精修**，生成「精修稿」；
   - 视频走教学结构；知乎/网页文章走文章结构（作者问题、核心主张、论证链、例子、反例、可迁移方法、金句、自测）；
5. **阅读 / 追问**：
   - 左侧读笔记，右侧对话；选中文字可「引用选中内容」；
   - 走同一个 AI 接口；对话只在本次运行保存；
6. **导出 / 预览**：选择「初稿 / 精修稿」，单条浏览器下载，多条打包 ZIP。

> 初稿 / 精修稿只在本次运行有效，服务停止会清空；请及时导出。

---

## 4. 数据与隐私

- 只监听 `127.0.0.1`；无账号、无云端、无遥测；
- 导入只读你选择的本地文件；
- 只有点「AI 精修 / 追问」时，才把**当前笔记 + 原文段落**发给你配置的 AI 接口；
- API Key 只保存在本机；也可用环境变量 `INFOSORT_AI_API_KEY`；
- 导出默认走浏览器下载；设置里可开“同时保存到输出目录”。

### 合规提醒

- 只导入**你自己可访问、并有权保存**的内容；
- 不内建平台登录、抓取、绕过风控/付费/DRM；
- 不提供发布/分享到平台的功能；
- 个人学习使用；分发或商用前请自行评估版权与平台协议。

---

## 5. 常见问题

**打开 8765 只有 JSON / “前端未构建”？**
源码运行需要构建前端：`cd frontend && npm install && npm run build`，或直接运行 `quickstart.bat`。

**`quickstart.bat` 说缺 uv / npm？**
按提示安装后重新打开终端；脚本不会自动安装环境。

**找不到 exe？**
GitHub 源码里没有 `dist/`。要么用 Releases 的打包版，要么按「方式 B」从源码运行。

**插件装不上？**
Chrome 应用商店搜索名称；Edge 需允许来自其他商店的扩展。

**导入 0 条？**
确认是 BiliShelf 的 JSON/CSV、MarkDownload 的 `.md`，或 yt-dlp `info.json` 目录；B 站多 P 用带 `?p=N` 的链接分别下载。

**没有字幕怎么办？**
设置页「准备检查」看 yt-dlp / ffmpeg / 语音模型是否就绪；缺文字条目导入后会排队转写。

**AI 精修失败？**
检查 Base URL / 模型 / Key；推理模型把“最大输出 tokens”调大或换非推理模型；错误会显示原因。

**需要代理？**
AI 接口能否直连取决于你的网络；InfoSort 本身不联网（除你配置的 AI 接口）。

---

## 6. 开发 / 打包

```powershell
uv sync
uv run python -m pytest
uv run python -m infosort serve
uv run pyinstaller --noconfirm infosort.spec   # 生成 dist/InfoSort
```

- 数据目录：`%LOCALAPPDATA%\InfoSort`（可用 `INFOSORT_DATA_ROOT` 覆盖）；
- 设计文档只在本地 `docs/`，不随仓库发布；接入远程前请按 [REMOTE-CHECKLIST.md](REMOTE-CHECKLIST.md) 清理历史。
- 限制：单条 ≤90 分钟、单次 ≤20 条/≤120 分钟、单条 ≤24k 字、每日 ≤10 次运行。
