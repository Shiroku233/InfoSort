# InfoSort

> 把已收藏的视频 / 文章，变成可编辑、可检索、可自学的 Markdown 笔记。
>
> 本地运行：不上传、不登录平台、不抓取；只处理你自己导出的文件。
>
> **最小前置**：Chrome + 两个浏览器插件；yt-dlp、ffmpeg、语音模型、Ollama、AI Key **全部可选**。
> InfoSort 顶部和设置页有「准备检查」，会列出缺什么、怎么装。

---

## 0. 开始前：准备导出工具

InfoSort 本身不采集内容。你需要先用浏览器插件 / 下载工具把收藏**导出成本地文件**，再交给 InfoSort。
推荐统一使用 **Chrome**（InfoSort 启动时也会优先打开 Chrome）。

| 用途 | 工具 | 产出 |
|---|---|---|
| B 站收藏夹 | **BiliShelf**（Chrome 插件） | 一个 `.json` 或 `.csv` 文件（含收藏夹名） |
| 知乎 / 网页文章 | **MarkDownload**（Chrome 插件） | 一个 `.md` 文件（标题、正文、来源链接） |
| 单条视频（进阶，可选） | **yt-dlp**（命令行，不是插件） | 含 `info.json` + 字幕的文件夹 |

### 0.1 安装

1. 打开 Chrome；
2. 地址栏进入 Chrome 应用商店，搜索 **BiliShelf** 和 **MarkDownload**，点“添加到 Chrome”；
3. 把两个插件图标固定到工具栏（拼图图标 → 图钉）。

> 用 Edge 也可以，但需要允许安装 Chrome 商店的扩展；装好后在 InfoSort 里仍建议用 Chrome 打开。

**InfoSort 不打包 yt-dlp / ffmpeg**。补文字、截取画面需要它们，设置页会检测并给出安装命令：

```powershell
winget install yt-dlp.yt-dlp
winget install Gyan.FFmpeg
```

装完重启 InfoSort，再打开设置页点“重新检测”。只用 BiliShelf/MarkDownload 导入和生成初稿，不需要这两个工具。

设置页「准备检查」会同时检测：Chrome、yt-dlp、ffmpeg/ffprobe、语音转写模型、Ollama、AI 接口；缺哪项就给出命令或入口。

### 0.2 导出 B 站收藏夹（BiliShelf）

1. 在 Chrome 里登录 B 站，打开你的收藏夹页面；
2. 点工具栏的 **BiliShelf** 图标；
3. 选择 **导出 / Export**，格式选 **JSON**（推荐）或 **CSV**；
4. 保存到固定目录，例如：

```
E:\Exports\bilibili\
```

一个 JSON/CSV 里会包含收藏夹名称、视频标题、UP 主、链接、简介等。

### 0.3 保存知乎 / 网页文章（MarkDownload）

1. 打开要保存的知乎文章（或任意网页）；
2. 点 **MarkDownload** 图标；
3. 点 **Download Markdown**；
4. 保存到固定目录，例如：

```
E:\Exports\zhihu\
```

### 0.4 可选：yt-dlp 下载目录

如果你已经在用 yt-dlp，把下载目录（含 `*.info.json` 和 `.vtt/.srt`）直接交给 InfoSort 即可。
B 站多 P 视频建议带 `?p=N` 的链接分别下载，InfoSort 会按 P 建条目。

### 0.5 把这些文件导入 InfoSort

1. 双击 `dist\InfoSort\InfoSort.exe`，Chrome 自动打开 `http://127.0.0.1:8765`；
2. 顶部选 **导入**；
3. 两种方式任选：
   - **拖拽**：把 BiliShelf 的 `.json/.csv`、MarkDownload 的 `.md` 或 `.zip` 拖进虚线框（可多选）；
   - **选择文件夹**：点「选择文件夹」选 `E:\Exports\bilibili`（适合整个导出目录，不经过浏览器逐文件上传）；
4. 等待解析完成，库页出现条目；
   - 若用「粘贴路径 → 预览」，会列出全部条目，可勾选后只导入选中的；
5. 导入后会自动给缺文字条目排队转写，失败会显示原因。

> 超过 90 分钟的视频按边界不处理；网课请按 P 拆开导入。

### 0.6 各平台批量获取收藏（按难度排序）

| 平台 | 推荐批量方式 | 难度/风险 |
|---|---|---|
| **B 站收藏夹** | BiliShelf 导出 JSON/CSV | 低 |
| **知乎收藏夹** | MarkDownload「下载所有标签页」 | 低 |
| **抖音喜欢/收藏** | 开源下载器 / yt-dlp + 自己的 cookie | 中高（平台 ToS） |
| **小红书收藏** | 逐篇 MarkDownload；批量不可靠 | 高，暂缓 |

**知乎批量：**

1. 打开知乎收藏夹页，先滚到底，让条目加载出来；
2. 按住 Ctrl 逐个点开要保存的文章（一次 10–30 个标签页）；
3. 在任意标签页右键 → MarkDownload → **Download All Tabs as Markdown**；
4. 所有 `.md` 会保存到 MarkDownload 设置的目录；
5. 把整个文件夹拖进 InfoSort → 预览/勾选 → 导入。

**抖音：**

- 没有官方批量导出。推荐开源工具 **DouyinDownloader**（CornerLittleDust，支持喜欢/收藏/收藏夹，Windows 有现成包）；
- 把视频下载到固定目录，例如：

```
E:\Exports\douyin\
  7351234567890123456\
    video.mp4
    video.json
```

- InfoSort 现在支持这种「mp4 + 同名 JSON」目录：自动读取标题、作者、分享链接、时长，直接用本地 mp4 转写/抽帧，**不需要再让 yt-dlp 下载一遍**；
- 只处理**你自己账号、自己可见**的内容；不批量传播、不商用。

**小红书：**

- 网页端能打开的单篇笔记用 MarkDownload 保存；批量只能多开标签页后「Download All Tabs」；
- 多图/登录/风控限制多，InfoSort 不做小红书专用抓取；
- 第三方批量工具风险最高，自行评估。

> 共同原则：InfoSort 不登录平台、不存 cookie、不后台抓取；批量获取由你在浏览器/本地工具里完成，InfoSort 只读导出文件。

---

## 1. 每天怎么用

三个主页面：**导入 / 库 / 运行**。

1. **导入**：见上一节；
2. **库**：搜索、筛选、勾选；每行可补文字、截取关键画面；
3. **运行**：
   - 选模板（简明 / 标准 / 汇总）；
   - 可选「加关键画面」（默认无，较慢）；
   - 可选「本地模型」（默认开，Ollama 不可用时自动降级为抽取式）；
   - 点 **生成初稿** → 每条笔记可 **导出 / 预览 / 阅读·追问**；
4. **AI 精修**（可选）：
   - 先在右下角 ⚙ 设置里填 AI 接口：Base URL、模型名、API Key；
   - 在初稿卡片点 **AI 精修**，生成「精修稿」；
   - 知乎/网页文章会走**文章专用结构**（作者问题、核心主张、论证链、例子、反例、可迁移方法、金句、自测），不套视频时间戳；
   - 导出 / 预览 时再选「初稿」或「精修稿」；
5. **阅读 / 追问**：
   - 左侧读笔记，右侧对话；
   - 选中文字 → 「引用选中内容」→ 提问；
   - 走同一个 AI 接口，对话只在本次运行保存。

> **会话缓存**：初稿 / 精修稿只在本次运行有效，服务停止会清空。
> 页面顶部有提示，请及时导出 `.md`。

---

## 2. 数据与隐私

- 只监听 `127.0.0.1`；没有账号、云端、遥测；
- 导入只读你选择的本地文件；
- 只有你点「AI 精修 / 追问」时，才会把**当前笔记 + 原文段落**发给你配置的 AI 接口；
- API Key 只保存在本机；也可用环境变量 `INFOSORT_AI_API_KEY`；
- 导出走浏览器下载，默认不写服务器目录（设置里可开“同时保存到输出目录”）。

### 合规提醒

- 只导入**你自己可访问、并有权保存**的内容；
- 不内建平台登录、抓取、绕过风控/付费/DRM；
- 不提供发布/分享到平台的功能；
- 个人学习使用；分发或商用前请自行评估版权与平台协议。

---

## 3. 常见问题

**插件装不上？**
Chrome 应用商店搜索名称；Edge 需允许“来自其他应用商店的扩展”，装完仍建议用 Chrome 打开 InfoSort。

**导入显示 0 条？**
确认选的是 BiliShelf 导出的 JSON/CSV，或 MarkDownload 保存的 `.md`，或 yt-dlp 的 `info.json` 目录；也可把文件片段发我适配。

**没有字幕怎么办？**
导入后会自动排队转写（需要本机已装 faster-whisper 与模型；一键 exe 已内置运行环境）。失败/超 90 分钟会保持「缺文字」。

**初稿/精修稿不见了？**
会话缓存，重启服务即清空；请先导出。导出文件在浏览器下载目录。

**AI 精修失败？**
检查 ⚙ 里的 Base URL / 模型 / Key；推理模型把“最大输出 tokens”调大或换非推理模型；错误会显示原因。

**需要代理？**
AI 接口是否可直连取决于你的网络；InfoSort 本身不联网（除你配置的 AI 接口）。

---

## 4. 从源码运行 / 开发

```powershell
uv sync
uv run python -m pytest
uv run python -m infosort serve          # http://127.0.0.1:8765
uv run python -m infosort import .demo\samples
uv run python -m infosort summarize --ids <id> --style standard --t1
```

- 数据目录：`%LOCALAPPDATA%\InfoSort`（可用 `INFOSORT_DATA_ROOT` 覆盖）；
- 打包：`uv run pyinstaller --noconfirm infosort.spec`；
- 设计文档在本地 `docs/`，**不随仓库发布**；接入远程前请按 [REMOTE-CHECKLIST.md](REMOTE-CHECKLIST.md) 清理历史。

### 限制

- 单条 ≤90 分钟（超过不处理，网课按 P）；
- 单次 ≤20 条 / 总时长 ≤120 分钟；
- 单条正文 ≤24,000 字；
- 每日运行 ≤10 次；本地模型 ≤40 次/运行；
- 只写 Markdown；不覆盖已有文件。

### 技术栈

Python 3.12 + FastAPI + SQLite(FTS5) + React/Vite；本地 T1 用 Ollama；可选 faster-whisper 转写。
