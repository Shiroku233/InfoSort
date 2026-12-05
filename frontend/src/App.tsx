import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import DOMPurify from "dompurify";
import { marked } from "marked";
import * as api from "./api";
import type {
  AISettings,
  Estimate,
  Item,
  Preview,
  Settings,
  Stats,
  Style,
  TaskInfo,
} from "./api";

type Tab = "import" | "library" | "run";

const STYLE_LABEL: Record<Style, string> = {
  brief: "简明 · 约 300–800 字",
  standard: "标准 · 完整提纲",
  digest: "汇总 · 多条合并",
};

const STATUS_LABEL: Record<string, string> = {
  ready: "有文字",
  needs_text: "缺字幕",
  needs_review: "待核对",
  summarized: "已导出",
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
  const [selectedPreview, setSelectedPreview] = useState<Set<number>>(new Set());
  const [importing, setImporting] = useState(false);
  const [dragActive, setDragActive] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const folderInput = useRef<HTMLInputElement>(null);

  const [style, setStyle] = useState<Style>("standard");
  const [plan, setPlan] = useState<{ estimate: Estimate; decision: api.Decision; duration_text: string } | null>(null);
  const [running, setRunning] = useState(false);
  const [runErrors, setRunErrors] = useState<string[]>([]);
  const [tasks, setTasks] = useState<Record<string, TaskInfo>>({});
  const [itemTask, setItemTask] = useState<Record<string, string>>({});
  const notified = useRef<Set<string>>(new Set());
  const [includeFrames, setIncludeFrames] = useState(false);
  const [useT1, setUseT1] = useState(true);
  const [rawResults, setRawResults] = useState<api.RawItemMeta[]>([]);
  const [notes, setNotes] = useState<Record<string, api.NotesResponse["notes"]>>({});
  const [notePreview, setNotePreview] = useState<{
    itemId: string;
    kind: "raw" | "processed";
    title: string;
    markdown: string;
  } | null>(null);
  const [reader, setReader] = useState<{
    itemId: string;
    kind: "raw" | "processed";
    title: string;
  } | null>(null);
  const [chatLog, setChatLog] = useState<Record<string, api.ChatMessage[]>>({});
  const [chatQuote, setChatQuote] = useState("");
  const [selectionText, setSelectionText] = useState("");
  const [chatInput, setChatInput] = useState("");
  const [chatBusy, setChatBusy] = useState(false);
  const [chooser, setChooser] = useState<{
    itemId: string;
    title: string;
    mode: "download" | "preview";
  } | null>(null);
  const [aiSettings, setAiSettings] = useState<AISettings | null>(null);
  const [aiForm, setAiForm] = useState({ base_url: "", model: "", api_key: "", max_tokens: 0 });
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [tools, setTools] = useState<api.ToolsStatus | null>(null);
  const [setup, setSetup] = useState<api.SetupStatus | null>(null);
  const [setupOpen, setSetupOpen] = useState(false);

  const selectedIds = useMemo(() => Array.from(selected), [selected]);
  const selectedKey = useMemo(() => [...selectedIds].sort().join(","), [selectedIds]);
  const selectedDuration = useMemo(
    () => items.filter((item) => selected.has(item.id)).reduce((sum, item) => sum + (item.duration_sec ?? 0), 0),
    [items, selected],
  );
  const t1 = settings?.t1_enabled ?? false;
  const readerNote = reader ? notes[reader.itemId]?.[reader.kind] : undefined;
  const readerKey = reader ? `${reader.itemId}:${reader.kind}` : "";
  const chooserNotes = chooser ? (notes[chooser.itemId] ?? {}) : {};
  const toolRows = tools
    ? [
        { key: "yt_dlp", label: "yt-dlp", data: tools.yt_dlp },
        { key: "ffmpeg", label: "ffmpeg", data: tools.ffmpeg },
        { key: "ffprobe", label: "ffprobe", data: tools.ffprobe },
      ]
    : [];

  const notify = useCallback((kind: "info" | "error" | "ok", text: string) => {
    setMessage({ kind, text });
  }, []);

  useEffect(() => {
    if (!message) return;
    const timer = window.setTimeout(() => setMessage(null), 6000);
    return () => window.clearTimeout(timer);
  }, [message]);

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
    api.getAISettings().then(setAiSettings).catch(() => undefined);
    api.getSetup().then(setSetup).catch(() => undefined);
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
    setSelectedPreview(new Set());
    try {
      const data = await api.previewImport(importPath.trim());
      setPreview(data);
      setSelectedPreview(new Set(data.items.map((item) => item.index)));
      notify("info", "预览完成，勾选要导入的条目后再确认");
    } catch (error) {
      showError(error);
    } finally {
      setImporting(false);
    }
  }

  async function handleUpload(files: File[]) {
    if (files.length === 0) return;
    setImporting(true);
    try {
      const paths = files.map(
        (file) => (file as File & { webkitRelativePath?: string }).webkitRelativePath || file.name,
      );
      const data = await api.uploadImport(files, paths);
      for (const task of data.asr_tasks ?? []) {
        setTasks((current) => ({ ...current, [task.id]: task }));
        setItemTask((current) => ({ ...current, [task.item_id]: task.id }));
      }
      notify(
        "ok",
        `上传导入完成：新增 ${data.created} 条，重复 ${data.skipped} 条，缺文字 ${data.needs_text} 条`,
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

  async function handleImport() {
    if (!importPath.trim()) return;
    if (preview && selectedPreview.size === 0) {
      notify("error", "至少勾选一条再导入");
      return;
    }
    setImporting(true);
    try {
      const refreshItemsAfterImport = async () => {
        await Promise.all([refreshItems(), refreshStats()]);
      };
      const data = await api.importPath(
        importPath.trim(),
        preview ? Array.from(selectedPreview) : undefined,
      );
      for (const task of data.asr_tasks ?? []) {
        setTasks((current) => ({ ...current, [task.id]: task }));
        setItemTask((current) => ({ ...current, [task.item_id]: task.id }));
      }
      notify(
        "ok",
        `导入完成：新增 ${data.created} 条，缺少文字 ${data.needs_text} 条，已自动排队转写`,
      );
      setPreview(null);
      await refreshItemsAfterImport();
      setTab("library");
    } catch (error) {
      showError(error);
    } finally {
      setImporting(false);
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
      const label = task.kind === "asr" ? "文字" : task.kind === "frames" ? "关键画面" : "AI 精修";
      if (task.status === "done") {
        notify("ok", `${label}完成：${task.title || task.item_id.slice(-8)}`);
        void refreshItems();
        void refreshStats();
        if (task.kind === "process") void refreshNotes(task.item_id);
      } else {
        notify("error", `${label}失败：${task.title || task.item_id.slice(-8)} · ${task.message}`);
      }
    }
  }, [tasks, notify, refreshItems, refreshStats]);

  useEffect(() => {
    if (settings) setUseT1(settings.t1_enabled);
  }, [settings]);

  useEffect(() => {
    if (settingsOpen) {
      api.getTools().then(setTools).catch(() => undefined);
    }
  }, [settingsOpen]);

  useEffect(() => {
    if (aiSettings) {
      setAiForm({
        base_url: aiSettings.base_url,
        model: aiSettings.model,
        api_key: "",
        max_tokens: aiSettings.max_tokens ?? 0,
      });
    }
  }, [aiSettings]);

  async function refreshNotes(itemId: string) {
    try {
      const data = await api.getNotes(itemId);
      setNotes((current) => ({ ...current, [itemId]: data.notes }));
    } catch (error) {
      showError(error);
    }
  }

  async function handleGenerateRaw() {
    if (selectedIds.length === 0) return;
    setRunning(true);
    setRunErrors([]);
    setRawResults([]);
    try {
      const data = await api.generateRaw({
        item_ids: selectedIds,
        style,
        t1: useT1,
        include_frames: includeFrames,
      });
      setRawResults(data.items);
      setRunErrors(data.errors);
      await Promise.all(data.items.map((entry) => refreshNotes(entry.item_id)));
      notify("ok", `初稿完成：${data.items.length} 条`);
      await Promise.all([refreshItems(), refreshStats()]);
    } catch (error) {
      if (error instanceof api.ApiError) {
        const detail = error.detail;
        if (detail && typeof detail === "object" && "errors" in detail) {
          setRunErrors((detail as { errors?: string[] }).errors ?? []);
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

  async function handleProcess(itemId: string) {
    try {
      const task = await api.processNote(itemId);
      setTasks((current) => ({ ...current, [task.id]: task }));
      setItemTask((current) => ({ ...current, [itemId]: task.id }));
    } catch (error) {
      showError(error);
    }
  }

  async function saveDownload(response: Response) {
    if (!response.ok) {
      let detail = `下载失败（${response.status}）`;
      try {
        const data = (await response.json()) as { detail?: string };
        if (data.detail) detail = data.detail;
      } catch {
        // 保留默认错误
      }
      throw new Error(detail);
    }
    const disposition = response.headers.get("Content-Disposition") ?? "";
    const match = disposition.match(/filename\*=UTF-8''([^;]+)/);
    const filename = match ? decodeURIComponent(match[1]) : "InfoSort.md";
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  }

  async function downloadNote(itemId: string, kind: "raw" | "processed") {
    try {
      await saveDownload(
        await fetch(`/api/notes/${itemId}/download?kind=${kind}`),
      );
    } catch (error) {
      showError(error);
    }
  }

  async function downloadZip(kind: "raw" | "processed") {
    const items = rawResults
      .filter((entry) => notes[entry.item_id]?.[kind])
      .map((entry) => ({ item_id: entry.item_id, kind }));
    if (items.length === 0) {
      notify("info", "没有可导出的笔记");
      return;
    }
    try {
      await saveDownload(
        await fetch("/api/notes/download-zip", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ items }),
        }),
      );
    } catch (error) {
      showError(error);
    }
  }

  function showPreview(itemId: string, kind: "raw" | "processed") {
    const note = notes[itemId]?.[kind];
    if (!note) return;
    const title = rawResults.find((entry) => entry.item_id === itemId)?.title ?? itemId.slice(-8);
    setNotePreview({
      itemId,
      kind,
      title,
      markdown: note.content,
    });
  }

  function openReader(itemId: string, kind: "raw" | "processed", title: string) {
    setReader({ itemId, kind, title });
    setChatQuote("");
    setSelectionText("");
    setChatInput("");
  }

  async function openItemReader(item: Item) {
    if (!item.notes || item.notes.length === 0) {
      notify("info", "这条还没有初稿：先在「运行」页生成初稿，再回来追问");
      return;
    }
    const kind = item.notes.includes("processed") ? "processed" : "raw";
    await refreshNotes(item.id);
    openReader(item.id, kind, item.title);
  }

  async function sendChat() {
    if (!reader || !chatInput.trim()) return;
    const question = chatInput.trim();
    const key = `${reader.itemId}:${reader.kind}`;
    const history = [...(chatLog[key] ?? []), { role: "user" as const, content: question }];
    setChatLog((current) => ({ ...current, [key]: history }));
    setChatInput("");
    setChatBusy(true);
    try {
      const result = await api.chat({
        item_id: reader.itemId,
        kind: reader.kind,
        messages: history,
        quote: chatQuote,
      });
      setChatLog((current) => ({
        ...current,
        [key]: [...history, { role: "assistant", content: result.answer }],
      }));
      setChatQuote("");
    } catch (error) {
      showError(error);
    } finally {
      setChatBusy(false);
    }
  }

  async function handleSaveAI(payload: {
    base_url: string;
    model: string;
    api_key?: string;
    max_tokens?: number;
  }) {
    try {
      setAiSettings(await api.saveAISettings(payload));
      notify("ok", "外部 AI 设置已保存");
    } catch (error) {
      showError(error);
    }
  }

  async function handleMaterial(kind: "asr" | "frames", item: Item) {
    try {
      const task =
        kind === "asr" ? await api.startAsr(item.id) : await api.startFrames(item.id, 4);
      setTasks((current) => ({ ...current, [task.id]: task }));
      setItemTask((current) => ({ ...current, [item.id]: task.id }));
      notify("info", kind === "asr" ? `开始给《${item.title}》补文字（后台）…` : `开始给《${item.title}》抽关键画面（后台）…`);
    } catch (error) {
      showError(error);
    }
  }

  async function handleSaveSettings(payload: {
    output_dir?: string;
    t1_enabled?: boolean;
    export_write_file?: boolean;
  }) {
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

  function toggleAllVisible() {
    const allSelected = items.length > 0 && items.every((item) => selected.has(item.id));
    setSelected(allSelected ? new Set() : new Set(items.map((item) => item.id)));
  }

  return (
    <div className="app">
      <header className="topbar">
        <div>
          <div className="brand">
            <span className="brand-mark">IS</span>
            <div>
              <h1>InfoSort</h1>
              <p className="subtitle">把已收藏的视频/文章，变成可编辑、可检索、可引用的 Markdown。</p>
            </div>
          </div>
          <p className="meta-line">数据目录：{health?.data_root ?? "—"} · v{health?.version ?? "—"}</p>
        </div>
        <div className="badges">
          <span className="badge">条目 <strong>{stats?.total ?? health?.items ?? 0}</strong></span>
          <span className="badge">有文字 <strong>{stats?.by_status?.ready ?? 0}</strong></span>
          <span className="badge">缺文字 <strong>{stats?.by_status?.needs_text ?? 0}</strong></span>
          <span className={`badge ${t1 ? "accent" : ""}`}>本地模型 {t1 ? "开" : "关"}</span>
          <span className={`badge ${aiSettings?.has_key ? "accent" : ""}`}>
            AI {aiSettings?.has_key ? "已配" : "未配"}
          </span>
        </div>
      </header>

      <nav className="tabs">
        {(
          [
            ["import", "导入"],
            ["library", "库"],
            ["run", `运行${selected.size ? ` · ${selected.size}` : ""}`],
          ] as [Tab, string][]
        ).map(([key, label]) => (
          <button key={key} className={tab === key ? "tab active" : "tab"} onClick={() => setTab(key)}>
            {label}
          </button>
        ))}
      </nav>

      <div className="session-note">
        初稿 / 精修稿仅本次运行有效，请及时导出；服务停止后缓存会清空。
      </div>

      {setup && setup.missing > 0 && (
        <div className="setup-banner">
          <span>
            准备检查：{setup.missing} 项可选工具未就绪（不影响导入和初稿）
          </span>
          <button onClick={() => setSetupOpen(true)}>查看准备清单</button>
        </div>
      )}

      <button className="settings-fab" onClick={() => setSettingsOpen(true)} title="设置" aria-label="打开设置">
        ⚙
      </button>

      {message && (
        <div className={`banner ${message.kind}`} onClick={() => setMessage(null)}>
          {message.text}
        </div>
      )}

      <main>
        {tab === "import" && (
          <section className="card">
            <h2>导入已有内容</h2>
            <p className="hint">
              选择你**已经导出到本机**的文件或文件夹；只读取，不登录、不采集。
              导入后会自动给缺文字的条目排队转写。
            </p>
            <div className="import-cards">
              {[
                {
                  title: "B 站收藏夹",
                  tag: "BiliShelf · JSON / CSV",
                  desc: "用 BiliShelf 浏览器扩展导出收藏夹，收藏夹名会一起带入。",
                  example: "E:\\DevTools\\Projects\\InfoSort\\.demo\\real",
                },
                {
                  title: "yt-dlp 下载目录",
                  tag: "info.json + 字幕",
                  desc: "视频下载工具 yt-dlp 保存的文件夹，里面有 info.json 和 vtt/srt 字幕。",
                  example: "E:\\Exports\\yt-dlp",
                },
                {
                  title: "网页 Markdown",
                  tag: "MarkDownload · .md",
                  desc: "知乎、网页文章：用 MarkDownload 插件保存成 .md。",
                  example: "E:\\Exports\\zhihu",
                },
              ].map((card) => (
                <button
                  key={card.title}
                  className="import-card"
                  onClick={() => setImportPath(card.example)}
                >
                  <span className="import-tag">{card.tag}</span>
                  <strong>{card.title}</strong>
                  <span className="import-desc">{card.desc}</span>
                  <code>{card.example}</code>
                </button>
              ))}
            </div>
            <p className="hint">
              点卡片填入示例路径，也可以直接粘贴自己的路径或文件位置。
              超过 90 分钟的视频、抓不到字幕的条目会保持「缺文字」。
            </p>

            <div
              className={`dropzone ${dragActive ? "active" : ""}`}
              onDragOver={(event) => {
                event.preventDefault();
                setDragActive(true);
              }}
              onDragLeave={() => setDragActive(false)}
              onDrop={(event) => {
                event.preventDefault();
                setDragActive(false);
                void handleUpload(Array.from(event.dataTransfer.files));
              }}
            >
              <strong>{importing ? "正在上传并解析…" : "把导出的文件拖到这里"}</strong>
              <span className="hint">
                支持 BiliShelf 的 .json/.csv、MarkDownload 的 .md、yt-dlp 文件夹里的文件（可多选），
                也可以直接拖 zip。
              </span>
              <div className="row">
                <button type="button" onClick={() => fileInput.current?.click()} disabled={importing}>
                  选择文件
                </button>
                <button
                  type="button"
                  onClick={() => folderInput.current?.click()}
                  disabled={importing}
                >
                  选择文件夹
                </button>
              </div>
              <input
                ref={fileInput}
                type="file"
                multiple
                hidden
                accept=".json,.csv,.md,.html,.htm,.zip,.info.json"
                onChange={(event) => {
                  void handleUpload(Array.from(event.target.files ?? []));
                  event.target.value = "";
                }}
              />
              <input
                ref={(element) => {
                  folderInput.current = element;
                  element?.setAttribute("webkitdirectory", "");
                  element?.setAttribute("directory", "");
                }}
                type="file"
                multiple
                hidden
                onChange={(event) => {
                  void handleUpload(Array.from(event.target.files ?? []));
                  event.target.value = "";
                }}
              />
            </div>

            <p className="hint">或者粘贴本机路径（适合大文件夹，不经过浏览器上传）：</p>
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
              <button
                className="primary"
                onClick={handleImport}
                disabled={importing || !preview || selectedPreview.size === 0}
              >
                确认导入{preview ? `（${selectedPreview.size}）` : ""}
              </button>
            </div>
            {preview && (
              <div className="preview">
                <div className="preview-meta row">
                  <span>
                    来源 {preview.source_tool} · 文件 {preview.files} 个 · 条目 {preview.total} 条
                  </span>
                  <span className="spacer" />
                  <label className="checkbox">
                    <input
                      type="checkbox"
                      checked={
                        preview.items.length > 0 &&
                        preview.items.every((item) => selectedPreview.has(item.index))
                      }
                      onChange={(event) =>
                        setSelectedPreview(
                          event.target.checked
                            ? new Set(preview.items.map((item) => item.index))
                            : new Set(),
                        )
                      }
                    />
                    全选
                  </label>
                  <span>
                    已选 {selectedPreview.size} / {preview.items.length}
                  </span>
                </div>
                {preview.total > preview.items.length && (
                  <p className="hint">
                    只显示前 {preview.items.length} 条；可先导入这批，再重新预览剩余条目。
                  </p>
                )}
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
                      <th className="check" />
                      <th>平台</th>
                      <th>标题</th>
                      <th>时长</th>
                      <th>文本</th>
                    </tr>
                  </thead>
                  <tbody>
                    {preview.items.map((item) => (
                      <tr key={item.index}>
                        <td className="check">
                          <input
                            type="checkbox"
                            checked={selectedPreview.has(item.index)}
                            onChange={() =>
                              setSelectedPreview((current) => {
                                const next = new Set(current);
                                if (next.has(item.index)) next.delete(item.index);
                                else next.add(item.index);
                                return next;
                              })
                            }
                          />
                        </td>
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
                <option value="summarized">已导出</option>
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
                  <th className="check">
                    <input
                      type="checkbox"
                      checked={items.length > 0 && items.every((item) => selected.has(item.id))}
                      onChange={toggleAllVisible}
                      aria-label="全选当前列表"
                    />
                  </th>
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
                        ? "转写中…"
                        : "截取中…"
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
                          disabled={!item.notes || item.notes.length === 0}
                          onClick={() => void openItemReader(item)}
                          title={
                            item.notes && item.notes.length > 0
                              ? "打开笔记，右侧追问"
                              : "先生成初稿，才能追问"
                          }
                        >
                          阅读/追问
                        </button>
                        <button
                          disabled={busy || tooLong || item.status !== "needs_text"}
                          onClick={() => void handleMaterial("asr", item)}
                          title={tooLong ? "超过 90 分钟，按边界不处理" : "下载音频并本地转写（需要 yt-dlp 与 faster-whisper）"}
                        >
                          {item.status === "needs_text" ? "补文字" : "已有文字"}
                        </button>
                        <button
                          disabled={busy || !item.url || item.frames > 0 || tooLong}
                          onClick={() => void handleMaterial("frames", item)}
                          title={tooLong ? "超过 90 分钟，按边界不处理" : "无需字幕：下载低清视频抽 4 张关键画面；生成时插入原文段落"}
                        >
                          {item.frames > 0 ? `已截 ${item.frames} 张` : "截取画面"}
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
            <div className="row wrap">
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
              <label className="checkbox">
                <input
                  type="checkbox"
                  checked={includeFrames}
                  onChange={(event) => setIncludeFrames(event.target.checked)}
                />
                加关键画面（默认无，较慢）
              </label>
              <label className="checkbox">
                <input
                  type="checkbox"
                  checked={useT1}
                  onChange={(event) => setUseT1(event.target.checked)}
                />
                使用本地模型（不可用自动降级为抽取式）
              </label>
              <span className="spacer" />
              <button className="primary" onClick={() => void handleGenerateRaw()} disabled={running || selected.size === 0}>
                {running && <span className="spinner" />}
                {running ? "生成中…" : "生成初稿"}
              </button>
            </div>

            <p className="hint">
              RAW = 本地生成的提纲/笔记，可直接预览；配置 AI 接口后可逐条精修成精修稿，最后选择下载哪一份。生成后每条右侧有「阅读/追问」。
            </p>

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
                  条缺字幕：建议先回「库」补文字（导入后会自动排队），否则只能按简介生成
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
            </div>

            {rawResults.length > 0 && (
              <div className="result">
                <div className="row">
                  <h3>已生成 {rawResults.length} 份初稿</h3>
                  <span className="spacer" />
                  <button onClick={() => void downloadZip("raw")}>全部下载初稿</button>
                  <button onClick={() => void downloadZip("processed")}>全部下载精修稿</button>
                </div>
                <ul className="note-list">
                  {rawResults.map((entry) => {
                    const entryNotes = notes[entry.item_id] ?? {};
                    const entryTask = itemTask[entry.item_id]
                      ? tasks[itemTask[entry.item_id]]
                      : undefined;
                    const busy = entryTask?.status === "running";
                    return (
                      <li key={entry.item_id} className="note-card">
                        <div className="note-meta">
                          <strong>{entry.title}</strong>
                          <span>
                            {entry.engine === "T1" ? "本地模型" : "抽取式"}
                            {entry.model && entry.model !== "none" ? ` · ${entry.model}` : ""}
                            {entry.t1_fallback ? " · 已降级" : ""}
                            {entry.frames ? ` · 画面 ${entry.frames}` : ""}
                          </span>
                        </div>
                        <div className="note-actions">
                          <button
                            onClick={() =>
                              setChooser({
                                itemId: entry.item_id,
                                title: entry.title,
                                mode: "download",
                              })
                            }
                          >
                            导出
                          </button>
                          <button
                            onClick={() =>
                              setChooser({
                                itemId: entry.item_id,
                                title: entry.title,
                                mode: "preview",
                              })
                            }
                          >
                            预览
                          </button>
                          <button
                            onClick={() =>
                              openReader(
                                entry.item_id,
                                entryNotes.processed ? "processed" : "raw",
                                entry.title,
                              )
                            }
                          >
                            阅读/追问
                          </button>
                          {!entryNotes.processed && aiSettings?.has_key && (
                            <button
                              disabled={busy}
                              onClick={() => void handleProcess(entry.item_id)}
                            >
                              {busy ? "精修中…" : "AI 精修"}
                            </button>
                          )}
                          {entryTask && (
                            <span
                              className={
                                busy
                                  ? "note-task running"
                                  : entryTask.status === "error"
                                    ? "note-task error"
                                    : "note-task"
                              }
                              title={entryTask.message}
                            >
                              {busy
                                ? "精修中…"
                                : entryTask.status === "error"
                                  ? "精修失败"
                                  : "精修完成"}
                            </span>
                          )}
                        </div>
                      </li>
                    );
                  })}
                </ul>
              </div>
            )}
          </section>
        )}

        {settingsOpen && settings && (
          <div className="modal-backdrop" onClick={() => setSettingsOpen(false)}>
            <div
              className="modal settings-modal"
              onClick={(event) => event.stopPropagation()}
            >
              <div className="modal-head">
                <h3>设置</h3>
                <div className="row">
                  <button onClick={() => setSettingsOpen(false)} aria-label="关闭设置">
                    ×
                  </button>
                </div>
              </div>
              <div className="settings-body">
                <div className="settings-section">
                  <h3>输出与下载</h3>
                  <label className="field block">
                    输出目录（勾选“同时保存”时写入）
                    <input
                      defaultValue={settings.output_dir}
                      onBlur={(event) =>
                        void handleSaveSettings({ output_dir: event.target.value })
                      }
                    />
                  </label>
                  <label className="checkbox">
                    <input
                      type="checkbox"
                      checked={settings.export_write_file ?? false}
                      onChange={(event) =>
                        void handleSaveSettings({
                          export_write_file: event.target.checked,
                        })
                      }
                    />
                    下载时同时保存到这个目录（默认只走浏览器下载）
                  </label>
                </div>
                <div className="settings-section">
                  <h3>本地模型</h3>
                  <label className="checkbox">
                    <input
                      type="checkbox"
                      checked={settings.t1_enabled}
                      onChange={(event) =>
                        void handleSaveSettings({ t1_enabled: event.target.checked })
                      }
                    />
                    Ollama：{settings.t1_model ?? "qwen2.5:7b"}（不可用时自动降级为抽取式）
                  </label>
                </div>

                <div className="settings-section">
                  <h3>外部工具（补文字 / 截取画面需要）</h3>
                  <p className="hint">
                    InfoSort 不打包这些工具；只检测本机是否可用。装好后重启 InfoSort。
                  </p>
                  {toolRows.length === 0 ? (
                    <p className="hint">检测中…</p>
                  ) : (
                    <div className="tool-list">
                      {toolRows.map((row) => (
                        <div key={row.key} className="tool-row">
                          <span className={`tool-status ${row.data.found ? "ok" : "missing"}`}>
                            {row.data.found ? "✓" : "✗"}
                          </span>
                          <strong>{row.label}</strong>
                          <span className="tool-version" title={row.data.path}>
                            {row.data.found
                              ? row.data.version || row.data.path
                              : "未找到"}
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                  <div className="row">
                    <button
                      onClick={() => {
                        void api.getTools().then(setTools);
                      }}
                    >
                      重新检测
                    </button>
                  </div>
                  {tools && (
                    <pre className="tool-hint">
                      {tools.hints.yt_dlp}
                      {"\n"}
                      {tools.hints.ffmpeg}
                      {"\n"}
                      {tools.hints.restart}
                    </pre>
                  )}
                </div>

                <div className="settings-section">
                  <h3>AI 接口（可选，OpenAI 兼容）</h3>
                  <p className="hint">
                    填任意兼容 <code>/chat/completions</code> 的服务（DeepSeek / OpenAI / Moonshot / 本地 vLLM）。
                    只有点「AI 精修」时才会发送，初稿与精修稿都缓存在本次运行中。
                  </p>
                  <label className="field block">
                    Base URL
                    <input
                      value={aiForm.base_url}
                      placeholder="https://api.deepseek.com/v1"
                      onChange={(event) => setAiForm({ ...aiForm, base_url: event.target.value })}
                    />
                  </label>
                  <label className="field block">
                    模型名
                    <input
                      value={aiForm.model}
                      placeholder="deepseek-chat"
                      onChange={(event) => setAiForm({ ...aiForm, model: event.target.value })}
                    />
                  </label>
                  <label className="field block">
                    最大输出 tokens（0 = 不设限，交给服务商默认；推理模型建议 8000+）
                    <input
                      type="number"
                      min={0}
                      max={32000}
                      value={aiForm.max_tokens}
                      onChange={(event) =>
                        setAiForm({ ...aiForm, max_tokens: Number(event.target.value) || 0 })
                      }
                    />
                  </label>
                  <label className="field block">
                    API Key（本地保存；留空表示不修改）
                    <input
                      type="password"
                      value={aiForm.api_key}
                      placeholder={aiSettings?.has_key ? "已配置，留空保持不变" : "sk-…"}
                      onChange={(event) => setAiForm({ ...aiForm, api_key: event.target.value })}
                    />
                  </label>
                  <div className="row">
                    <button
                      className="primary"
                      onClick={() =>
                        void handleSaveAI({
                          base_url: aiForm.base_url,
                          model: aiForm.model,
                          max_tokens: aiForm.max_tokens,
                          api_key: aiForm.api_key || undefined,
                        })
                      }
                    >
                      保存 AI 接口设置
                    </button>
                    <span className="hint">
                      {aiSettings?.has_key ? "Key 已配置" : "Key 未配置"}
                      {aiSettings?.key_from_env ? "（来自环境变量）" : ""}
                    </span>
                  </div>
                </div>

                <div className="settings-section">
                  <h3>限制</h3>
                  <ul className="limit-list">
                    <li>单次 ≤20 条、总时长 ≤120 分钟、单条 ≤90 分钟（超过不处理，网课请按 P 导入）</li>
                    <li>单条正文 ≤24,000 字；每日运行 ≤10 次；本地模型 ≤40 次/运行</li>
                    <li>下载不覆盖本地文件；会话缓存停止服务后清空</li>
                  </ul>
                </div>
                <p className="hint">
                  数据目录：{health?.data_root ?? "—"}（版本 {health?.version ?? "—"}）
                </p>
                <div className="row">
                  <button onClick={() => setSetupOpen(true)}>准备检查</button>
                  <span className="hint">查看还缺哪些可选工具，以及怎么装。</span>
                </div>
              </div>
            </div>
          </div>
        )}
      </main>

      <footer className="footer">
        本地运行 · 无登录 · 不采集 · 只写 Markdown（docs/05、docs/06）
      </footer>

      {notePreview && (
        <div className="modal-backdrop" onClick={() => setNotePreview(null)}>
          <div className="modal" onClick={(event) => event.stopPropagation()}>
            <div className="modal-head">
              <h3>
                {notePreview.title} · {notePreview.kind === "raw" ? "初稿" : "精修稿"}
              </h3>
              <div className="row">
                <button
                  onClick={() => {
                    const target = notePreview;
                    setNotePreview(null);
                    openReader(target.itemId, target.kind, target.title);
                  }}
                >
                  阅读/追问
                </button>
                <button
                  onClick={() =>
                    void navigator.clipboard?.writeText(notePreview.markdown)
                  }
                >
                  复制 Markdown
                </button>
                <button onClick={() => setNotePreview(null)} aria-label="关闭预览">
                  ×
                </button>
              </div>
            </div>
            <div
              className="markdown-body"
              dangerouslySetInnerHTML={{ __html: mdToHtml(notePreview.markdown) }}
            />
          </div>
        </div>
      )}
      {reader && readerNote && (
        <div className="modal-backdrop" onClick={() => setReader(null)}>
          <div className="modal reader-modal" onClick={(event) => event.stopPropagation()}>
            <div className="modal-head">
              <h3>{reader.title} · 追问</h3>
              <div className="row">
                <button onClick={() => setReader(null)} aria-label="关闭阅读">
                  ×
                </button>
              </div>
            </div>
            <div className="reader-body">
              <div
                className="reader-content markdown-body"
                onMouseUp={() => {
                  const text = window.getSelection()?.toString().trim() ?? "";
                  if (text) setSelectionText(text.slice(0, 2000));
                }}
                dangerouslySetInnerHTML={{ __html: mdToHtml(readerNote.content) }}
              />
              <aside className="chat-pane">
                <div className="chat-messages">
                  {(chatLog[readerKey] ?? []).length === 0 && (
                    <p className="hint">
                      选中左侧文字可以引用；提问只基于这篇笔记，对话不会保存到下次运行。
                    </p>
                  )}
                  {(chatLog[readerKey] ?? []).map((message, index) => (
                    <div key={index} className={`chat-msg ${message.role}`}>
                      {message.role === "assistant" ? (
                        <div
                          className="markdown-body chat-markdown"
                          dangerouslySetInnerHTML={{ __html: mdToHtml(message.content) }}
                        />
                      ) : (
                        message.content
                      )}
                    </div>
                  ))}
                  {chatBusy && (
                    <div className="chat-msg assistant">
                      <span className="hint">思考中…</span>
                    </div>
                  )}
                </div>
                {chatQuote ? (
                  <div className="chat-quote">
                    <span>{chatQuote}</span>
                    <button onClick={() => setChatQuote("")} aria-label="取消引用">
                      ×
                    </button>
                  </div>
                ) : (
                  selectionText && (
                    <button
                      className="quote-btn"
                      onClick={() => {
                        setChatQuote(selectionText);
                        setSelectionText("");
                      }}
                    >
                      引用选中内容
                    </button>
                  )
                )}
                <div className="chat-input">
                  <textarea
                    value={chatInput}
                    placeholder={
                      aiSettings?.has_key ? "针对这篇笔记提问…（Enter 发送）" : "先在设置里配置 AI 接口"
                    }
                    onChange={(event) => setChatInput(event.target.value)}
                    onKeyDown={(event) => {
                      if (event.key === "Enter" && !event.shiftKey) {
                        event.preventDefault();
                        void sendChat();
                      }
                    }}
                  />
                  <button
                    className="primary"
                    disabled={chatBusy || !chatInput.trim() || !aiSettings?.has_key}
                    onClick={() => void sendChat()}
                  >
                    {chatBusy ? "回答中…" : "发送"}
                  </button>
                </div>
              </aside>
            </div>
          </div>
        </div>
      )}
      {chooser && (
        <div className="modal-backdrop" onClick={() => setChooser(null)}>
          <div className="modal chooser-modal" onClick={(event) => event.stopPropagation()}>
            <div className="modal-head">
              <h3>
                {chooser.mode === "download" ? "导出" : "预览"} · {chooser.title}
              </h3>
              <button onClick={() => setChooser(null)} aria-label="关闭选择">
                ×
              </button>
            </div>
            <div className="version-list">
              <button
                disabled={!chooserNotes.raw}
                onClick={() => {
                  const target = chooser;
                  setChooser(null);
                  if (target.mode === "download") void downloadNote(target.itemId, "raw");
                  else showPreview(target.itemId, "raw");
                }}
              >
                <strong>初稿</strong>
                <span>本地生成，未经 AI 精修；快、免费</span>
              </button>
              <button
                disabled={!chooserNotes.processed}
                onClick={() => {
                  const target = chooser;
                  setChooser(null);
                  if (target.mode === "download") void downloadNote(target.itemId, "processed");
                  else showPreview(target.itemId, "processed");
                }}
              >
                <strong>精修稿</strong>
                <span>外部 AI 教学笔记；有例子、误区、自测</span>
              </button>
            </div>
            {chooserNotes.processed && aiSettings?.has_key && (
              <div className="row">
                <button
                  onClick={() => {
                    const itemId = chooser.itemId;
                    setChooser(null);
                    void handleProcess(itemId);
                  }}
                >
                  重新精修
                </button>
                <span className="hint">重新调用 AI，会覆盖当前精修稿</span>
              </div>
            )}
          </div>
        </div>
      )}
      {setupOpen && setup && (
        <div className="modal-backdrop" onClick={() => setSetupOpen(false)}>
          <div className="modal setup-modal" onClick={(event) => event.stopPropagation()}>
            <div className="modal-head">
              <h3>准备检查</h3>
              <button onClick={() => setSetupOpen(false)} aria-label="关闭准备检查">
                ×
              </button>
            </div>
            <div className="setup-body">
              <p className="hint">{setup.note}</p>
              <div className="setup-list">
                {setup.items.map((item) => (
                  <div key={item.key} className="setup-item">
                    <span className={`tool-status ${item.ok ? "ok" : "missing"}`}>
                      {item.ok ? "✓" : "✗"}
                    </span>
                    <div className="setup-text">
                      <strong>{item.label}</strong>
                      <span>{item.detail}</span>
                      {!item.ok && <code>{item.guide}</code>}
                    </div>
                  </div>
                ))}
              </div>
              <div className="settings-section">
                <h3>浏览器插件（导入来源）</h3>
                <p className="hint">
                  在 Chrome 应用商店搜索安装：<strong>BiliShelf</strong>（B 站收藏夹导出）、
                  <strong>MarkDownload</strong>（知乎/网页保存 Markdown）。
                </p>
              </div>
              <div className="row">
                <button
                  onClick={() => {
                    void api.getSetup().then(setSetup);
                  }}
                >
                  重新检测
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function mdToHtml(markdown: string): string {
  const normalized = markdown.replace(/\]\(\.\.\/assets\//g, "](/api/files/assets/");
  return DOMPurify.sanitize(marked.parse(normalized) as string);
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
