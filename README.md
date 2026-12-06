# InfoSort

把**已经收藏**的视频 / 文章，变成可编辑、可检索、可引用的 Markdown 笔记。

本地单用户：只监听 `127.0.0.1`，不登录平台、不抓取内容、无账号、无遥测；只读你导出的文件，只写 `.md`。

## 如何开始

**源码运行**：

```powershell
git clone https://github.com/shiroku233/InfoSort.git InfoSort; 
cd InfoSort; 
.\quickstart.bat
```

下载仓库 ZIP ，解压后在目录里运行 `.\quickstart.bat`。
脚本会检查 `uv` / `npm` → 安装 Python 依赖 → 构建前端 → 启动并打开 <http://127.0.0.1:8765>。首次约 1–3 分钟。

**打包版**：解压后双击根目录的 `InfoSort.exe`（必须和 `_internal` 同目录），浏览器会自动打开 `8765`。

> 首次运行可能提示「未知发布者」或「Windows 已保护你的电脑」：exe 未做代码签名，属正常现象。
> 点「更多信息 → 仍要运行」即可；也可先 `Unblock-File .\InfoSort-0.1.1-win64.zip` 再解压。下载后建议用 Release 页面的 SHA256 校验。

> 源码运行需要先装 `uv` 和 Node.js，见「前置准备」；打包版不需要。

## 导出平台收藏

InfoSort 不采集内容，只读你导出的本地文件。先导出：

- **B 站收藏夹**：浏览器 装 **BiliShelf**插件 → 导出 `.json` / `.csv`
- **知乎 / 网页文章**：装 **MarkDownload** → 保存 `.md`
- **视频 + 字幕**：`yt-dlp --write-info-json --write-subs`
- **抖音 / 小红书 / 本地视频**：`mp4` + 同名 `json` 目录

## 使用说明

1. **导入**：拖文件 / zip、选整个文件夹，或粘贴本机路径预览后再导入。
2. **库**：搜索、筛选、勾选；缺文字的条目可「补文字」，视频可「截取画面」。
3. **运行**：选模板（`brief` / `standard` / `digest`）→ 生成初稿；配置 AI 后可逐条精修。
4. **阅读 / 追问**：打开笔记，选中文字可引用提问。
5. **导出**：单条下载或打包 ZIP，初稿 / 精修稿任选。

> 初稿 / 精修稿只在本次服务运行期间缓存，停止服务会清空；请及时导出。

## 前置准备

源码运行需要：

| 需要 | 安装 |
|---|---|
| Windows 10/11 64 位 | |
| uv（管理 Python 3.12） | `winget install astral-sh.uv` |
| Node.js 20+ | `winget install OpenJS.NodeJS.LTS` |
| Chrome（可选） | 装 BiliShelf / MarkDownload |

打包版已内置 Python 和前端，不需要以上环境。

可选组件可以在「设置 → 准备检查 → 一键安装可选组件」里装，带进度、支持断点续传：

| 组件 | 下载体积 | 用于 |
|---|---|---|
| yt-dlp | 约 24 MB | 补文字、下载视频 |
| ffmpeg + ffprobe | 约 200 MB | 截取关键画面 |
| Whisper medium | 约 1.5 GB | 无字幕视频转写 |
| Ollama + qwen2.5:7b | 约 6.5 GB | 本地模型 T1 |

- 源码运行要「补文字」，先执行 `uv sync --extra asr`（或 `quickstart.bat -WithAsr`），再下载语音模型；
- 不装 Ollama 也能用规则抽取式初稿，不影响主流程。

数据目录：源码运行在项目 `data/`；打包版在 `%LOCALAPPDATA%\InfoSort`（exe 同级有 `data/infosort.db` 时优先用它）。可用 `INFOSORT_DATA_ROOT` 覆盖。

## 限制与隐私

**能力边界**：不登录平台、不抓取、不存 Cookie；不提供发布到平台的功能；不打包 yt-dlp / ffmpeg / Ollama；只写 Markdown，删掉 InfoSort 也能用。

| 限制 | 默认值 |
|---|---|
| 单次条数 / 总时长 | 20 条 / 120 分钟（总时长超限需确认） |
| 单条时长 | 90 分钟（超限不处理，请按分 P 导入） |
| 单条正文 | 24,000 字（最多分 6 块） |
| 本地模型调用 | 40 次/运行、4 次/条 |
| 每日运行 | 10 次 |

**隐私**：只监听 `127.0.0.1`；无账号、无云端、无遥测；只有点「AI 精修 / 追问」时才把当前笔记 + 原文段落发给你配置的接口，Key 只存本机（或 `INFOSORT_AI_API_KEY`）。

**合规**：只导入你自己可访问、并有权保存的内容；不绕过付费 / DRM；个人学习使用，分发或商用前请自行评估版权与平台协议。
