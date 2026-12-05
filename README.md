# InfoSort

> **把已经收藏的视频/文章，变成可编辑、可检索、可引用的 Markdown 摘要。**
>
> InfoSort 不采集内容：它只导入你用现有开源工具导出的文件，做轻量提炼，写出 `.md`。

**状态**：v0.8 已开工（2026-12-04）。文档与约定冻结；v0.1 骨架跑通（导入 / 库 / 限制 / T0 / T1 可选 / CLI / 本地 API / Web UI / exe 打包），待真实样本校准。
**一句话**：**不做采集器，做采集器的下游；不追求全自动，追求“选中的内容真的被消化”。**

---

## 1. 先看结论

1. **采集交给现有工具。** B 站用 BiliShelf / BilibiliHistoryFetcher / yt-dlp，小红书/知乎用 Obsidian Source Sync 等；InfoSort 只读导出文件。这样法律边界更清楚，工程也小一个量级。[可行性与风险](docs/02-feasibility-and-risks.md)
2. **AI 尽量轻。** 默认 T0 抽取式摘要（零模型、零费用）；想要更顺的改写，再开 T1 本地小模型（1.5B–7B，Ollama）。不接云、不做 Agent、不做向量库。[技术栈](docs/04-tech-stack.md)
3. **只出 Markdown。** 不做 Word/PDF/Notion；生成的文件在 Obsidian/任意编辑器里可直接改。[笔记规范](docs/06-note-and-output-spec.md)
4. **单视频是主打。** 1 条 → 1 份 `standard`/`brief`；多条只做 5–20 条的 `digest`，不做 500 条一键全自动。
5. **限制是核心功能。** 单条 ≤90 分钟、单次 ≤20 条/≤120 分钟、单条 ≤24k 字、T1 调用上限；超限必须确认；长网课按分 P/章节。[数据约定](docs/05-data-and-file-conventions.md)
6. **只做 Windows 本地，开源不商业化。** 先自用，再逐步开源；不做 Mac/Linux/NAS/移动端；保留以后加移动端只读的接口。
7. **先验证 T0 够不够。** 用 20 条真实收藏跑抽取式摘要；如果够用，就不必上模型。Phase 0 一周即可判断。

---

## 2. 文档索引

| 文档 | 内容 | 什么时候读 |
|---|---|---|
| [00 愿景与范围](docs/00-vision-and-scope.md) | 问题、定位、原则、旅程、版本边界 | 先读，统一“为什么做” |
| [01 市场调研](docs/01-market-research.md) | 市场分层、案例、能力矩阵、机会缺口 | 判断“站在哪” |
| [02 可行性与风险](docs/02-feasibility-and-risks.md) | 采集/法律边界、成本、限制、Go/No-Go | 判断“能不能做” |
| [03 系统架构](docs/03-architecture.md) | 导入/选择/限制/提炼/输出、外部工具契约 | 判断“怎么搭” |
| [04 技术栈](docs/04-tech-stack.md) | Python/SQLite/React/T0/T1、不用的东西 | 判断“用什么搭” |
| [05 数据与文件约定](docs/05-data-and-file-conventions.md) | ID、实体、目录、frontmatter、限制、导入契约 | 开工前冻结 |
| [06 笔记与输出规范](docs/06-note-and-output-spec.md) | brief/standard/digest、引用、质量 rubric | 决定“输出长什么样” |
| [07 轻量提炼设计](docs/07-summarizer-design.md) | T0 抽取、T1 本地模型、分块、校验、防注入 | 决定“AI 怎么干活” |
| [08 路线图与 MVP](docs/08-roadmap-and-mvp.md) | Phase 0、3–4 周 MVP、验收、开源清单 | 决定“先做什么” |
| [09 最终决策与执行参数](docs/09-decisions-and-open-questions.md) | 已定决策、工具链、默认参数、执行顺序 | 执行前必读 |
| [10 执行交接（一页纸）](docs/10-execution-handoff.md) | 工具链命令、最小功能、验收、不要做什么 | 直接交给执行者 |
| [11 开工前准备清单](docs/11-prework-checklist.md) | 阻塞项、环境实测、待拍板问题 | 开工前对齐 |
| [12 安装与使用](docs/12-install-and-usage.md) | 源码/exe 两种用法、数据位置、限制、隐私 | 自己用/分享时读 |
| [13 MVP 自检](docs/13-mvp-self-check.md) | 验收对照、契约核对、已知缺口 | 交付/复盘时读 |
| [附录：资料来源](docs/appendix-sources.md) | 引用链接与访问日期 | 查证时用 |

**三条阅读路径**

- 10 分钟：本页 + 00 的「定位/原则」+ 02 的「法律边界」。
- 30 分钟：03 的「架构图」+ 05 的「限制」+ 06 的「模板」。
- 准备开工：05 + 06 + 07 + 08，先冻结导入格式、限制和模板。

---

## 3. 约定速览

| 项 | 约定 |
|---|---|
| 输入 | 用户提供的导出文件夹：JSON/CSV/Markdown/HTML/SRT/VTT |
| 不做的输入 | 平台登录、Cookie、API 抓取、浏览器扩展 |
| 内部 ID | `item_id` ULID；`source_ref = platform:kind:id` |
| 输出 | 只写 `.md`；最小 frontmatter；不覆盖已有文件 |
| 摘要 | `brief`（150–300 字）/ `standard`（500–1200 字）/ `digest`（多条） |
| AI | 默认 T0 零模型；T1 本地小模型可选；云 API 不做 |
| 限制 | 单条 90 分钟、单次 20 条/120 分钟、单条 24k 字、T1 40 次/次 |
| 长课 | 按分 P/章节选 1–3 段；不默认整课 |
| 存储 | SQLite + Markdown 文件夹；不存视频/音频 |
| 开源 | MIT/Apache；不含采集器；不商业化 |

---

## 4. 不做什么（v1 明确排除）

- 不做平台采集/登录/签名/风控；不捆绑任何采集器。
- 不做 ASR 默认管线（只留“可选单条”接口）。
- 不做 Agent/多轮问答/自动研究/向量检索。
- 不做 Word/PDF/Notion/飞书输出。
- 不做 500 条一键全自动摘要。
- 不做 Mac/Linux/NAS/移动端/多用户。
- 不做商业化/托管服务。

---

## 5. 最终参数（已定，无需再问）

- **机器**：Legion Y7000 IRX10，i7-14650HX（16C/24T）+ RTX 5060 8GB；Windows。
- **采集工具**：BiliShelf（B 站收藏，JSON/CSV）+ yt-dlp（单视频信息/字幕）+ MarkDownload（知乎/网页 md）。
- **AI**：默认 T0；T1 默认 Qwen2.5-3B，7B Q4 可选。
- **默认输出**：单条 `standard`；多条 `digest`；只出 md。
- **默认限制**：单条 90 分钟（超过不处理，网课按 P 拆条）、单次 20 条/120 分钟、单条 24k 字、T1 40 次/次。
- **长网课**：按分 P/章节选 1–3 段。
- **发布**：先自用，再开源；不商业化；只开源 InfoSort，不含采集器。

执行顺序与验收见 [08](docs/08-roadmap-and-mvp.md) 和 [09](docs/09-decisions-and-open-questions.md)。

---

## 6. 调研声明

- 基于 2026-12-04 前的公开资料与产品文档；**未做用户访谈和大规模实测**。
- 产品/接口/协议会变；引用处给原始链接，关键结论以最新条款为准。
- 本文不构成法律意见；你使用的采集工具仍受平台协议约束，发布/分享前请自行评估。
- 竞品评级是“基于公开资料的主观判断”，不是实测。

---

## 7. 本地运行（v0.1 骨架）

```powershell
uv sync                        # 依赖（Python 3.12，由 uv 管理；见 docs/11）
uv run python -m pytest        # 导入器 / 限制 / T0 / 写出 测试
uv run python -m infosort import .demo\samples
uv run python -m infosort list
uv run python -m infosort summarize --ids <id> --style standard
uv run python -m infosort summarize --ids <id> --style digest --theme 信息管理
```

- 数据目录默认 `%LOCALAPPDATA%\InfoSort`，可用 `INFOSORT_DATA_ROOT` 覆盖；输出在 `<数据目录>\output\<日期>\`。
- 文件名 `YYYY-MM-DD - 标题 [平台-短id].md`；已存在则写 `.new.md`，不覆盖（docs/05 §6）。
- 有字幕的 B 站条目，时间戳可点击跳回原视频对应秒（`?t=25`）；不下载视频、不存截图。
- 测试样本是合成的（`tests/conftest.py`）；**真实 BiliShelf/yt-dlp 导出样本仍需你提供**，用于校对实际字段。
- 备份/迁移：复制 `infosort.db` + `output/`。
- 当前限制：T1（Ollama）未接，`--t1` 只做计数与拦截；Web UI 未开始。

---

## 8. 本地 API（v0.1）

```powershell
uv run python -m infosort serve            # 默认 127.0.0.1:8765
```

- 交互文档：`http://127.0.0.1:8765/docs`；只绑 127.0.0.1，无登录、无 Cookie。
- 端点：`GET /api/health`、`GET /api/items`、`GET /api/items/{id}`、`GET /api/collections`、
  `POST /api/import/preview`、`POST /api/import`、`POST /api/estimate`、`POST /api/runs`、
  `GET /api/runs`、`GET|PUT /api/settings`、`GET /api/stats`。
- 超限（>20 条、单条 >90 分钟等）返回 `409` + 具体原因；`estimate` 与 `runs` 共用同一套 policy。
- CORS 只放行 Vite 开发端口（5173），前端接入后不需要额外配置。

---

## 9. Web UI（v0.1）

```powershell
cd frontend
npm install
npm run dev        # 开发：http://127.0.0.1:5173（/api 代理到 8765）
npm run build      # 产物 frontend/dist，会被 infosort serve 直接托管
```

- 页面：导入（预览/确认）、库（搜索/筛选/勾选 + 每行「补字幕」「抽画面」）、
  运行（RAW/图片/T1、预览、润色、导出）、设置（输出目录、T1、外部 AI）。
- 笔记分两层：**RAW**（本地提纲，缓存）与 **processed**（调用外部 AI 润色，缓存）；
  运行页先生成 RAW，再按需润色，最后选择导出哪一份（详见 docs/15）。
- 「补字幕」= 后台任务：yt-dlp 下音频 → faster-whisper 转写 → 写回条目；
  导入后会自动给缺字幕条目排队。「抽画面」= 低清下载视频 → ffmpeg 抽 4 帧 →
  存 `output/assets/<短id>/`，重新生成时按时间插到原文段落里。
  两个任务都在页面内轮询进度，不需要终端。
- 构建完成后 `uv run python -m infosort serve` 打开 `http://127.0.0.1:8765` 就是完整界面；未构建时 `/` 返回 JSON 提示。
- 样式暂时用原生 CSS（docs/04 的 Tailwind + shadcn 留到稳定后再替换，不影响功能）。

---

## 10. T1 本地模型（可选）

```powershell
ollama pull qwen2.5:3b          # 先自己装 Ollama（模型约 2 GB，不进 InfoSort）
uv run python -m infosort summarize --ids <id> --t1
```

- T1 默认输出「提纲式笔记」：按原文主题分节（终端的历史 / Shell / 环境变量…），
  每节用原文信息句做要点，带时间戳；7B 单次看整篇字幕，覆盖度更好。
- 时间戳只能从输入字幕里选；模型没给时间戳时用该块起点。调用次数写进 `consumption_log.llm_calls`。
- 非 JSON/空结果/超时/Ollama 没开都**整条降级 T0**，并在 md 里标注实际引擎（T0 抽取式 / T1 本地模型）。
- 只连 `127.0.0.1:11434`；模型可用 `INFOSORT_T1_MODEL` 覆盖（默认 `qwen2.5:3b`，本机推荐 `qwen2.5:7b`），Web UI 设置页有开关。
- 单次 T1 调用上限仍由 policy 控制（≤40 次/运行，4 次/条）；digest 暂只汇总 T0（多条改写留到后续）。

### ASR（无字幕视频，可选）

```powershell
uv sync --extra asr
uv pip install --no-deps nvidia-cudnn-cu12==9.3.0.75   # Windows GPU 才需要
uv run python scripts/download_whisper.py              # medium → E:\DevTools\AI\Whisper\models\medium
setx INFOSORT_ASR_MODEL "E:\DevTools\AI\Whisper\models\medium"
```

- 单条：`uv run python -m infosort asr <本地音频/视频> --item <id> --out-srt out.srt`（写回条目，状态变 `ready`）。
- 批量：`uv run python scripts/asr_library.py --limit 3`（只处理 `needs_text` 的 B 站条目；yt-dlp 下音频 → ASR → 写回 → 删音频）。
- 实测：medium + RTX 5060，冷启动约 22s（含模型/cuDNN 加载），热转写约 6× 实时（5 秒音频 0.8s）；CUDA 缺库时自动退回 CPU。
- 质量优先用 7B：`ollama pull qwen2.5:7b`（RTX 5060 8GB 可跑，实测 58 tok/s），
  然后 `setx INFOSORT_T1_MODEL "qwen2.5:7b"`；3B 作为快速档。
- 模型目录可用 `INFOSORT_ASR_DIR` 覆盖；设备可用 `INFOSORT_ASR_DEVICE=cpu|cuda` 强制。

---

## 11. 打包 Windows exe

```powershell
cd frontend; npm install; npm run build; cd ..
uv run pyinstaller --noconfirm infosort.spec
dist\InfoSort\InfoSort.exe
```

- one-folder 产物 `dist\InfoSort\`（约 70 MB）；双击 exe = `serve` + 自动打开浏览器。
- 实测：exe 内 `/` 返回界面、`/api/import/preview` 解析 demo 样本、`/api/runs` 正常写出 md（`model: none`，模板与 jieba 都从 `_internal` 加载）。
- 不打包模型与采集器；安装/使用/限制/隐私见 [docs/12](docs/12-install-and-usage.md)。
