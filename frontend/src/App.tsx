import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import * as api from "./api";
import type {
  Estimate,
  Item,
  Preview,
  RunResult,
  Settings,
  Stats,
  Style,
  TaskInfo,
} from "./api";

type Tab = "import" | "library" | "run" | "settings";

const STYLE_LABEL: Record<Style, string> = {
  brief: "brief · 150–300 字",
  standard: "standard · 500–1,200 字",
  digest: "digest · 小批量汇总",
};

const STATUS_LABEL: Record<string, string> = {
  ready: "有文本",
  needs_text: "缺字幕",
  needs_review: "待核对",
  summarized: "已生成",
  archived: "已归档",
};

export default function App() {
  const [tab, setTab] = useState<Tab>("library");
  const [health, setHealth] = useState<{ version: string; items: number; data_root: string } | null>(null);
  const [stats, setStats] = useState<Stats | null>(null);
  const [items, setItems] = useState<Item[]>([]);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [queryDraft, setQueryDraft] = useState("");
  const [query, setQuery] = useState("");
  const [platform, setPlatform] = useState("");
  const [status, setStatus] = useState("");
  const [settings, setSettings] = useState<Settings | null>(null);
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState<{ kind: "info" | "error" | "ok"; text: string } | null>(null);

  const [importPath, setImportPath] = useState("");
  const [preview, setPreview] = useState<Preview | null>(null);
  const [importing, setImporting] = useState(false);

  const [style, setStyle] = useState<Style>("standard");
  const [theme, setTheme] = useState("");
  const [plan, setPlan] = useState<{ estimate: Estimate; decision: api.Decision; duration_text: string } | null>(null);
  const [running, setRunning] = useState(false);
  const [runErrors, setRunErrors] = useState<string[]>([]);
  const [needsConfirm, setNeedsConfirm] = useState(false);
  const [result, setResult] = useState<RunResult | null>(null);
  const [tasks, setTasks] = useState<Record<string, TaskInfo>>({});
  const [itemTask, setItemTask] = useState<Record<string, string>>({});
  const notified = useRef<Set<string>>(new Set());

  const selectedIds = useMemo(() => Array.from(selected), [selected]);
  const selectedKey = useMemo(() => [...selectedIds].sort().join(","), [selectedIds]);
  const selectedDuration = useMemo(
    () => items.filter((item) => selected.has(item.id)).reduce((sum, item) => sum + (item.duration_sec ?? 0), 0),
    [items, selected],
  );
  const t1 = settings?.t1_enabled ?? false;

  const notify = useCallback((kind: "info" | "error" | "ok", text: string) => {
    setMessage({ kind, text });
  }, []);

  const showError = useCallback((error: unknown) => {
    if (error instanceof api.ApiError) {
      const detail = error.detail;
      if (detail && typeof detail === "object" && "errors" in detail) {
        return;
      }
      notify("error", error.message);
    } else if (error instanceof Error) {
      notify("error", error.message);
    } else {
      notify("error", String(error));
    }
  }, [notify]);

  const refreshStats = useCallback(async () => {
    try {
      setStats(await api.stats());
    } catch (error) {
      showError(error);
    }
  }, [showError]);

  const refreshItems = useCallback(async () => {
    setLoading(true);
    try {
      const data = await api.listItems({ query, platform, status });
      setItems(data.items);
    } catch (error) {
      showError(error);
    } finally {
      setLoading(false);
    }
  }, [query, platform, status, showError]);

  useEffect(() => {
    api.health().then(setHealth).catch(showError);
    api.getSettings().then(setSettings).catch(showError);
    void refreshStats();
  }, [showError, refreshStats]);

  useEffect(() => {
    void refreshItems();
  }, [refreshItems]);

  useEffect(() => {
    if (tab !== "run" || selectedIds.length === 0) {
      setPlan(null);
      return;
    }
    let cancelled = false;
    setPlan(null);
    api
      .estimate(selectedIds, style, t1)
      .then((data) => {
        if (!cancelled) setPlan(data);
      })
      .catch((error) => {
        if (!cancelled) showError(error);
      });
    return () => {
      cancelled = true;
    };
  }, [tab, selectedKey, style, t1, showError, selectedIds]);

  async function handlePreview() {
    if (!importPath.trim()) {
      notify("error", "先填导出文件或文件夹路径");
      return;
    }
    setImporting(true);
    setPreview(null);
    try {
      setPreview(await api.previewImport(importPath.trim()));
      notify("info", "预览完成，确认后才会写库");
    } catch (error) {
      showError(error);
    } finally {
      setImporting(false);
    }
  }

  async function handleImport() {
    if (!importPath.trim()) return;
    setImporting(true);
    try {
      const data = await api.importPath(importPath.trim());
      notify(
        "ok",
        `导入完成：新增 ${data.created} 条，重复跳过 ${data.skipped}，缺字幕 ${data.needs_text}`,
      );
      setPreview(null);
      await Promise.all([refreshItems(), refreshStats()]);
      setTab("library");
    } catch (error) {
      showError(error);
    } finally {
      setImporting(false);
    }
  }

  async function handleRun(confirm = false) {
    if (selectedIds.length === 0) return;
    setRunning(true);
    setRunErrors([]);
    setNeedsConfirm(false);
    try {
      const data = await api.runSummaries(
        selectedIds,
        style,
        style === "digest" ? theme || null : null,
        t1,
        confirm,
      );
      setResult(data);
      notify("ok", `生成完成：${data.count} 个文件，用时 ${(data.elapsed_ms / 1000).toFixed(1)}s`);
      await Promise.all([refreshItems(), refreshStats()]);
    } catch (error) {
      if (error instanceof api.ApiError) {
        const detail = error.detail;
        if (detail && typeof detail === "object" && "errors" in detail) {
          const parsed = detail as { errors?: string[]; needs_confirm?: boolean };
          setRunErrors(parsed.errors ?? []);
          setNeedsConfirm(Boolean(parsed.needs_confirm));
        } else {
          setRunErrors([error.message]);
        }
      } else {
        showError(error);
      }
    } finally {
      setRunning(false);
    }
  }

  useEffect(() => {
    const running = Object.values(tasks).filter((task) => task.status === "running");
    if (running.length === 0) return;
    const timer = window.setInterval(async () => {
      const updates = await Promise.all(
        running.map((task) => api.getTask(task.id).catch(() => null)),
      );
      setTasks((current) => {
        const next = { ...current };
        for (const update of updates) if (update) next[update.id] = update;
        return next;
      });
    }, 1500);
    return () => window.clearInterval(timer);
  }, [tasks]);

  useEffect(() => {
    for (const task of Object.values(tasks)) {
      if (task.status === "running" || notified.current.has(task.id)) continue;
      notified.current.add(task.id);
      const label = task.kind === "asr" ? "字幕" : "关键画面";
      if (task.status === "done") {
        notify("ok", `${label}完成：${task.title || task.item_id.slice(-8)}`);
        void refreshItems();
        void refreshStats();
      } else {
        notify("error", `${label}失败：${task.title || task.item_id.slice(-8)} · ${task.message}`);
      }
    }
  }, [tasks, notify, refreshItems, refreshStats]);

  async function handleMaterial(kind: "asr" | "frames", item: Item) {
    try {
      const task =
        kind === "asr" ? await api.startAsr(item.id) : await api.startFrames(item.id, 4);
      setTasks((current) => ({ ...current, [task.id]: task }));
      setItemTask((current) => ({ ...current, [item.id]: task.id }));
      notify("info", kind === "asr" ? `开始给《${item.title}》补字幕（后台）…` : `开始给《${item.title}》抽关键画面（后台）…`);
    } catch (error) {
      showError(error);
    }
  }

  async function handleSaveSettings(payload: { output_dir?: string; t1_enabled?: boolean }) {
    try {
      const updated = await api.saveSettings(payload);
      setSettings(updated);
      notify("ok", "设置已保存");
    } catch (error) {
      showError(error);
    }
  }

  function toggle(id: string) {
    setSelected((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  function selectAllVisible() {
    setSelected(new Set(items.map((item) => item.id)));
  }

  return (
    <div className="app">
      <header className="topbar">
        <div>
          <h1>InfoSort</h1>
          <p className="subtitle">把已收藏的视频/文章，变成可编辑、可检索、可引用的 Markdown。</p>
        </div>
        <div className="badges">
          <span className="badge">条目 {stats?.total ?? health?.items ?? 0}</span>
          <span className="badge">有文本 {stats?.by_status?.ready ?? 0}</span>
          <span className="badge">缺字幕 {stats?.by_status?.needs_text ?? 0}</span>
          <span className="badge">T1 {t1 ? "开" : "关"}</span>
        </div>
      </header>

      <nav className="tabs">
        {(
          [
            ["import", "导入"],
            ["library", "库"],
            ["run", `运行${selected.size ? ` · ${selected.size}` : ""}`],
            ["settings", "设置"],
          ] as [Tab, string][]
        ).map(([key, label]) => (
          <button key={key} className={tab === key ? "tab active" : "tab"} onClick={() => setTab(key)}>
            {label}
          </button>
        ))}
      </nav>

      {message && (
        <div className={`banner ${message.kind}`} onClick={() => setMessage(null)}>
          {message.text}
        </div>
      )}

      <main>
        {tab === "import" && (
          <section className="card">
            <h2>导入导出文件</h2>
            <p className="hint">
              支持 BiliShelf JSON/CSV、yt-dlp 文件夹（info.json + vtt/srt）、MarkDownload/通用 Markdown。
              只读文件，不采集、不登录。
            </p>
            <div className="row">
              <input
                className="grow"
                placeholder="例如 E:\Exports\bilibili 或 E:\Exports\collection.json"
                value={importPath}
                onChange={(event) => setImportPath(event.target.value)}
              />
              <button onClick={handlePreview} disabled={importing}>
                预览
              </button>
              <button className="primary" onClick={handleImport} disabled={importing || !preview}>
                确认导入
              </button>
            </div>
            {preview && (
              <div className="preview">
                <div className="preview-meta">
                  来源 {preview.source_tool} · 文件 {preview.files} 个 · 条目 {preview.total} 条
                </div>
                {preview.warnings.length > 0 && (
                  <ul className="warnings">
                    {preview.warnings.map((warning) => (
                      <li key={warning}>{warning}</li>
                    ))}
                  </ul>
                )}
                <table>
                  <thead>
                    <tr>
                      <th>平台</th>
                      <th>标题</th>
                      <th>时长</th>
                      <th>文本</th>
                    </tr>
                  </thead>
                  <tbody>
                    {preview.items.slice(0, 10).map((item, index) => (
                      <tr key={`${item.title}-${index}`}>
                        <td>{item.platform}</td>
                        <td className="ellipsis">{item.title || "（无标题）"}</td>
                        <td>{formatDuration(item.duration_sec)}</td>
                        <td>
                          {item.chars} 字{item.segments ? ` / ${item.segments} 段` : ""}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        )}

        {tab === "library" && (
          <section className="card">
            <div className="row">
              <form
                className="row grow"
                onSubmit={(event) => {
                  event.preventDefault();
                  setQuery(queryDraft.trim());
                }}
              >
                <input
                  className="grow"
                  placeholder="搜索标题/正文（SQLite FTS5，中文分词）"
                  value={queryDraft}
                  onChange={(event) => setQueryDraft(event.target.value)}
                />
                <button type="submit">搜索</button>
              </form>
              <select value={platform} onChange={(event) => setPlatform(event.target.value)}>
                <option value="">全部平台</option>
                <option value="bilibili">B 站</option>
                <option value="zhihu">知乎</option>
                <option value="xhs">小红书</option>
                <option value="web">网页</option>
              </select>
              <select value={status} onChange={(event) => setStatus(event.target.value)}>
                <option value="">全部状态</option>
                <option value="ready">有文本</option>
                <option value="needs_text">缺字幕</option>
                <option value="summarized">已生成</option>
              </select>
            </div>

            <div className="row selection-bar">
              <span>
                显示 {items.length} 条 · 已选 {selected.size} 条 · 已选时长{" "}
                {formatDuration(selectedDuration)}
              </span>
              <span className="spacer" />
              <button onClick={selectAllVisible} disabled={items.length === 0}>
                全选当前
              </button>
              <button onClick={() => setSelected(new Set())} disabled={selected.size === 0}>
                清空选择
              </button>
              <button
                className="primary"
                disabled={selected.size === 0}
                onClick={() => setTab("run")}
              >
                去运行
              </button>
            </div>

            <table>
              <thead>
                <tr>
                  <th className="check" />
                  <th>标题</th>
                  <th>平台</th>
                  <th>时长</th>
                  <th>字数</th>
                  <th>状态</th>
                  <th>素材</th>
                </tr>
              </thead>
              <tbody>
                {items.map((item) => {
                  const activeTask = itemTask[item.id] ? tasks[itemTask[item.id]] : undefined;
                  const busy = activeTask?.status === "running";
                  const tooLong = (item.duration_sec ?? 0) > 90 * 60;
                  const taskText = !activeTask
                    ? ""
                    : busy
                      ? activeTask.kind === "asr"
                        ? "补字幕中…"
                        : "抽画面中…"
                      : activeTask.status === "done"
                        ? activeTask.kind === "asr"
                          ? "字幕已补"
                          : `画面 ${item.frames} 张`
                        : "失败";
                  return (
                    <tr key={item.id} className={selected.has(item.id) ? "selected" : ""}>
                      <td className="check">
                        <input
                          type="checkbox"
                          checked={selected.has(item.id)}
                          onChange={() => toggle(item.id)}
                        />
                      </td>
                      <td className="ellipsis" title={item.title}>
                        {item.title || "（无标题）"}
                      </td>
                      <td>{item.platform}</td>
                      <td>{item.duration_text}</td>
                      <td>{item.chars}</td>
                      <td>
                        <span className={`status ${item.status}`}>
                          {STATUS_LABEL[item.status] ?? item.status}
                        </span>
                      </td>
                      <td className="row-actions">
                        <button
                          disabled={busy || tooLong || item.status !== "needs_text"}
                          onClick={() => void handleMaterial("asr", item)}
                          title={tooLong ? "超过 90 分钟，按边界不处理" : "下载音频并本地转写（需要 yt-dlp 与 faster-whisper）"}
                        >
                          {item.status === "needs_text" ? "补字幕" : "已有字幕"}
                        </button>
                        <button
                          disabled={busy || !item.url || item.frames > 0 || tooLong}
                          onClick={() => void handleMaterial("frames", item)}
                          title={tooLong ? "超过 90 分钟，按边界不处理" : "无需字幕：下载低清视频抽 4 张关键画面；生成时插入原文段落"}
                        >
                          {item.frames > 0 ? `已抽 ${item.frames} 张` : "抽画面"}
                        </button>
                        {taskText && (
                          <span
                            className={
                              busy ? "task-running" : activeTask?.status === "done" ? "task-done" : "task-error"
                            }
                            title={activeTask?.message}
                          >
                            {taskText}
                          </span>
                        )}
                      </td>
                    </tr>
                  );
                })}
                {items.length === 0 && (
                  <tr>
                    <td colSpan={7} className="empty">
                      {loading ? "加载中…" : "（空）先导入导出文件，或换个筛选条件"}
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </section>
        )}

        {tab === "run" && (
          <section className="card">
            <h2>运行</h2>
            <div className="row">
              <label className="field">
                模板
                <select value={style} onChange={(event) => setStyle(event.target.value as Style)}>
                  {(Object.keys(STYLE_LABEL) as Style[]).map((key) => (
                    <option key={key} value={key}>
                      {STYLE_LABEL[key]}
                    </option>
                  ))}
                </select>
              </label>
              {style === "digest" && (
                <label className="field grow">
                  主题（留空按收藏夹/筛选自动生成）
                  <input value={theme} onChange={(event) => setTheme(event.target.value)} />
                </label>
              )}
              <span className="spacer" />
              <button className="primary" onClick={() => handleRun(false)} disabled={running || selected.size === 0}>
                {running ? "生成中…" : "生成 Markdown"}
              </button>
            </div>

            <div className="plan">
              <div>
                选中 <strong>{selected.size}</strong> 条 · 总时长{" "}
                <strong>{formatDuration(selectedDuration)}</strong>
              </div>
              {items.filter((item) => selected.has(item.id) && item.status === "needs_text").length >
                0 && (
                <div className="warn-line">
                  ! 有{" "}
                  {items.filter((item) => selected.has(item.id) && item.status === "needs_text").length}{" "}
                  条缺字幕：可回「库」页点「补字幕」，或直接生成（降级为标题/简介级）
                </div>
              )}
              {plan && (
                <div>
                  分块 {plan.estimate.chunks} · 预计 {plan.estimate.est_seconds}s · 输出{" "}
                  {plan.estimate.output_files} 个文件
                </div>
              )}
              {plan?.decision.warnings.map((warning) => (
                <div key={warning} className="warn-line">
                  ! {warning}
                </div>
              ))}
              {runErrors.map((error) => (
                <div key={error} className="error-line">
                  x {error}
                </div>
              ))}
              {needsConfirm && (
                <button onClick={() => handleRun(true)} disabled={running}>
                  确认超总时长，继续
                </button>
              )}
            </div>

            {result && (
              <div className="result">
                <h3>已生成 {result.count} 个文件</h3>
                {typeof result.t1_used === "number" && (
                  <p className="hint">
                    T1：改写 {result.t1_used} 条，降级 {result.t1_fallback ?? 0} 条
                    {result.t1_available === false ? "（Ollama 不可用，输出为 T0 摘要）" : ""}
                  </p>
                )}
                <ul>
                  {result.paths.map((path) => (
                    <li key={path}>
                      <code>{path}</code>
                      <button onClick={() => void navigator.clipboard?.writeText(path)}>复制路径</button>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </section>
        )}

        {tab === "settings" && settings && (
          <section className="card">
            <h2>设置</h2>
            <label className="field block">
              输出目录（绝对路径）
              <div className="row">
                <input
                  className="grow"
                  defaultValue={settings.output_dir}
                  onBlur={(event) => void handleSaveSettings({ output_dir: event.target.value })}
                />
              </div>
            </label>
            <label className="checkbox">
              <input
                type="checkbox"
                checked={settings.t1_enabled}
                onChange={(event) => void handleSaveSettings({ t1_enabled: event.target.checked })}
              />
              启用 T1（本地 Ollama：{settings.t1_model ?? "qwen2.5:7b"}；不可用自动降级 T0）
            </label>
            <div className="limits">
              <h3>硬限制</h3>
              <ul>
                <li>单次 ≤20 条、总时长 ≤120 分钟、单条 ≤90 分钟（超过不处理，网课请按 P 导入）</li>
                <li>单条正文 ≤24,000 字，分块 ≤6；超长截断提示</li>
                <li>daily 运行 ≤10 次；T1 ≤40 次/运行</li>
                <li>输出不覆盖：同名写 .new.md</li>
              </ul>
            </div>
            <p className="hint">数据目录：{health?.data_root ?? "—"}（版本 {health?.version ?? "—"}）</p>
          </section>
        )}
      </main>

      <footer className="footer">
        本地运行 · 无登录 · 不采集 · 只写 Markdown（docs/05、docs/06）
      </footer>
    </div>
  );
}

function formatDuration(seconds: number | null | undefined): string {
  if (!seconds || seconds <= 0) return "未知";
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  const rest = seconds % 60;
  return hours
    ? `${hours}:${String(minutes).padStart(2, "0")}:${String(rest).padStart(2, "0")}`
    : `${minutes}:${String(rest).padStart(2, "0")}`;
}
