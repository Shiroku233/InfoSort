import { useCallback, useEffect, useMemo, useState } from "react";
import * as api from "./api";
import type {
  AISettings,
  Decision,
  Estimate,
  Item,
  NotesResponse,
  RawItemMeta,
  Settings,
  SetupStatus,
  Stats,
  Style,
  ToolsStatus,
} from "./types";
import TopBar from "./components/TopBar";
import TabNav, { type Tab } from "./components/TabNav";
import Banner, { SessionNote, SetupBanner } from "./components/Banner";
import ImportPanel from "./components/ImportPanel";
import LibraryPanel from "./components/LibraryPanel";
import RunPanel from "./components/RunPanel";
import SettingsModal from "./components/modals/SettingsModal";
import ReaderModal from "./components/modals/ReaderModal";
import NotePreviewModal from "./components/modals/NotePreviewModal";
import ChooserModal from "./components/modals/ChooserModal";
import SetupModal from "./components/modals/SetupModal";
import { saveDownload } from "./lib/download";
import useImportFlow from "./hooks/useImportFlow";
import useTaskCenter from "./hooks/useTaskCenter";
import useReaderChat from "./hooks/useReaderChat";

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
  const [style, setStyle] = useState<Style>("standard");
  const [plan, setPlan] = useState<{ estimate: Estimate; decision: Decision; duration_text: string } | null>(null);
  const [running, setRunning] = useState(false);
  const [runErrors, setRunErrors] = useState<string[]>([]);
  const [useT1, setUseT1] = useState(true);
  const [rawResults, setRawResults] = useState<RawItemMeta[]>([]);
  const [notes, setNotes] = useState<Record<string, NotesResponse["notes"]>>({});
  const [notePreview, setNotePreview] = useState<{
    itemId: string;
    kind: "raw" | "processed";
    title: string;
    markdown: string;
  } | null>(null);
  const [chooser, setChooser] = useState<{
    itemId: string;
    title: string;
    mode: "download" | "preview";
  } | null>(null);
  const [aiSettings, setAiSettings] = useState<AISettings | null>(null);
  const [aiForm, setAiForm] = useState({ base_url: "", model: "", api_key: "", max_tokens: 0 });
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [tools, setTools] = useState<ToolsStatus | null>(null);
  const [setup, setSetup] = useState<SetupStatus | null>(null);
  const [setupOpen, setSetupOpen] = useState(false);

  const selectedIds = useMemo(() => Array.from(selected), [selected]);
  const selectedKey = useMemo(() => [...selectedIds].sort().join(","), [selectedIds]);
  const t1 = settings?.t1_enabled ?? false;
  const chooserNotes = chooser ? (notes[chooser.itemId] ?? {}) : {};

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
      if (detail && typeof detail === "object" && "errors" in detail) return;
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
      setItems((await api.listItems({ query, platform, status })).items);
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
    api.estimate(selectedIds, style, t1).then((data) => {
      if (!cancelled) setPlan(data);
    }).catch((error) => {
      if (!cancelled) showError(error);
    });
    return () => {
      cancelled = true;
    };
  }, [tab, selectedKey, style, t1, showError, selectedIds]);

  const refreshNotes = useCallback(async (itemId: string) => {
    try {
      const data = await api.getNotes(itemId);
      setNotes((current) => ({ ...current, [itemId]: data.notes }));
    } catch (error) {
      showError(error);
    }
  }, [showError]);

  const taskCenter = useTaskCenter({ notify, showError, refreshItems, refreshStats, refreshNotes });
  const importer = useImportFlow({ notify, showError, refreshItems, refreshStats, setTasks: taskCenter.setTasks, setItemTask: taskCenter.setItemTask, setTab });
  const readerChat = useReaderChat({ notify, showError, refreshNotes });
  const readerNote = readerChat.reader ? notes[readerChat.reader.itemId]?.[readerChat.reader.kind] : undefined;
  const readerKey = readerChat.reader ? `${readerChat.reader.itemId}:${readerChat.reader.kind}` : "";

  // 设置加载完后同步「是否用本地模型」的默认勾选
  useEffect(() => {
    if (settings) setUseT1(settings.t1_enabled);
  }, [settings]);

  // 打开设置时刷新外部工具状态
  useEffect(() => {
    if (settingsOpen) {
      api.getTools().then(setTools).catch(() => undefined);
    }
  }, [settingsOpen]);

  // AI 设置回来后填充表单（Key 留空表示不修改）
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

  async function handleGenerateRaw() {
    if (selectedIds.length === 0) return;
    const busySelected = selectedIds.filter(isItemBusy);
    if (busySelected.length > 0) {
      notify("error", `有 ${busySelected.length} 条正在转写/截取画面，请等完成后再运行`);
      return;
    }
    setRunning(true);
    setRunErrors([]);
    setRawResults([]);
    try {
      const data = await api.generateRaw({
        item_ids: selectedIds,
        style,
        t1: useT1,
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

  async function downloadNote(itemId: string, kind: "raw" | "processed") {
    try {
      await saveDownload(await fetch(`/api/notes/${itemId}/download?kind=${kind}`));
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
    setNotePreview({ itemId, kind, title, markdown: note.content });
  }

  async function handleSaveAI(payload: { base_url: string; model: string; api_key?: string; max_tokens?: number }) {
    try {
      setAiSettings(await api.saveAISettings(payload));
      notify("ok", "外部 AI 设置已保存");
    } catch (error) {
      showError(error);
    }
  }

  async function handleSaveSettings(payload: { output_dir?: string; t1_enabled?: boolean; export_write_file?: boolean }) {
    try {
      setSettings(await api.saveSettings(payload));
      notify("ok", "设置已保存");
    } catch (error) {
      showError(error);
    }
  }

  function isItemBusy(id: string): boolean {
    const taskId = taskCenter.itemTask[id];
    return Boolean(taskId && taskCenter.tasks[taskId]?.status === "running");
  }

  async function handleDeleteItem(item: Item) {
    const label = item.title || item.id.slice(-8);
    if (!window.confirm(`确定删除《${label}》？\n会删除字幕、笔记和已截画面；本地源视频不会删除。`)) {
      return;
    }
    try {
      await api.deleteItem(item.id);
      setSelected((current) => {
        const next = new Set(current);
        next.delete(item.id);
        return next;
      });
      setNotes((current) => {
        const next = { ...current };
        delete next[item.id];
        return next;
      });
      setRawResults((current) => current.filter((entry) => entry.item_id !== item.id));
      await Promise.all([refreshItems(), refreshStats()]);
      notify("ok", `已删除：${label}`);
    } catch (error) {
      showError(error);
    }
  }

  function toggle(id: string) {
    if (isItemBusy(id)) return;
    setSelected((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  function selectAllVisible() {
    setSelected(new Set(items.filter((item) => !isItemBusy(item.id)).map((item) => item.id)));
  }

  function toggleAllVisible() {
    const selectable = items.filter((item) => !isItemBusy(item.id));
    const allSelected = selectable.length > 0 && selectable.every((item) => selected.has(item.id));
    setSelected(allSelected ? new Set() : new Set(selectable.map((item) => item.id)));
  }

  return (
    <div className="app">
      <TopBar health={health} stats={stats} t1={t1} aiSettings={aiSettings} />
      <TabNav tab={tab} selectedCount={selected.size} onSelect={setTab} />
      <SessionNote />
      {setup && setup.missing > 0 && <SetupBanner missing={setup.missing} onOpen={() => setSetupOpen(true)} />}
      <button className="settings-fab" onClick={() => setSettingsOpen(true)} title="设置" aria-label="打开设置">
        ⚙
      </button>
      <Banner message={message} onClose={() => setMessage(null)} />

      <main>
        {tab === "import" && <ImportPanel {...importer} />}
        {tab === "library" && (
          <LibraryPanel
            queryDraft={queryDraft}
            setQueryDraft={setQueryDraft}
            setQuery={setQuery}
            platform={platform}
            setPlatform={setPlatform}
            status={status}
            setStatus={setStatus}
            items={items}
            selected={selected}
            setSelected={setSelected}
            loading={loading}
            tasks={taskCenter.tasks}
            itemTask={taskCenter.itemTask}
            onSelectAllVisible={selectAllVisible}
            onToggleAllVisible={toggleAllVisible}
            onToggle={toggle}
            onOpenItemReader={(item) => void readerChat.openItemReader(item)}
            onMaterial={(kind, item) => {
              setSelected((current) => {
                if (!current.has(item.id)) return current;
                const next = new Set(current);
                next.delete(item.id);
                return next;
              });
              void taskCenter.handleMaterial(kind, item);
            }}
            onDeleteItem={(item) => void handleDeleteItem(item)}
            onGoRun={() => setTab("run")}
          />
        )}
        {tab === "run" && (
          <RunPanel
            style={style}
            setStyle={setStyle}
            useT1={useT1}
            setUseT1={setUseT1}
            running={running}
            selected={selected}
            items={items}
            plan={plan}
            runErrors={runErrors}
            rawResults={rawResults}
            notes={notes}
            tasks={taskCenter.tasks}
            itemTask={taskCenter.itemTask}
            aiSettings={aiSettings}
            onGenerateRaw={() => void handleGenerateRaw()}
            onDownloadZip={(kind) => void downloadZip(kind)}
            onChooser={setChooser}
            onOpenReader={readerChat.openReader}
            onProcess={(itemId) => void taskCenter.handleProcess(itemId)}
          />
        )}
        {settingsOpen && settings && (
          <SettingsModal
            settings={settings}
            aiSettings={aiSettings}
            aiForm={aiForm}
            setAiForm={setAiForm}
            health={health}
            tools={tools}
            setTools={setTools}
            onSaveSettings={(payload) => void handleSaveSettings(payload)}
            onSaveAI={(payload) => void handleSaveAI(payload)}
            onOpenSetup={() => setSetupOpen(true)}
            onClose={() => setSettingsOpen(false)}
          />
        )}
      </main>

      <footer className="footer">本地运行 · 无登录 · 不采集 · 只写 Markdown</footer>

      {notePreview && <NotePreviewModal notePreview={notePreview} onOpenReader={readerChat.openReader} onClose={() => setNotePreview(null)} />}
      {readerChat.reader && readerNote && (
        <ReaderModal
          reader={readerChat.reader}
          readerNote={readerNote}
          readerKey={readerKey}
          chatLog={readerChat.chatLog}
          chatQuote={readerChat.chatQuote}
          setChatQuote={readerChat.setChatQuote}
          selectionText={readerChat.selectionText}
          setSelectionText={readerChat.setSelectionText}
          chatInput={readerChat.chatInput}
          setChatInput={readerChat.setChatInput}
          chatBusy={readerChat.chatBusy}
          aiSettings={aiSettings}
          onSendChat={() => void readerChat.sendChat()}
          onClose={() => readerChat.setReader(null)}
        />
      )}
      {chooser && (
        <ChooserModal
          chooser={chooser}
          chooserNotes={chooserNotes}
          aiSettings={aiSettings}
          onClose={() => setChooser(null)}
          onDownloadNote={(itemId, kind) => void downloadNote(itemId, kind)}
          onShowPreview={showPreview}
          onProcess={(itemId) => void taskCenter.handleProcess(itemId)}
        />
      )}
      {setupOpen && setup && <SetupModal setup={setup} setSetup={setSetup} onClose={() => setSetupOpen(false)} />}
    </div>
  );
}
