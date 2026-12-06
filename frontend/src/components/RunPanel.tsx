import type { Dispatch, SetStateAction } from "react";
import type {
  AISettings,
  Decision,
  Estimate,
  Item,
  NotesResponse,
  RawItemMeta,
  Style,
  TaskInfo,
} from "../types";
import { formatDuration } from "../lib/format";
import { STYLE_LABEL } from "../lib/labels";

type ChooserTarget = { itemId: string; title: string; mode: "download" | "preview" };

interface RunPanelProps {
  style: Style;
  setStyle: Dispatch<SetStateAction<Style>>;
  includeFrames: boolean;
  setIncludeFrames: Dispatch<SetStateAction<boolean>>;
  useT1: boolean;
  setUseT1: Dispatch<SetStateAction<boolean>>;
  running: boolean;
  selected: Set<string>;
  selectedDuration: number;
  items: Item[];
  plan: { estimate: Estimate; decision: Decision; duration_text: string } | null;
  runErrors: string[];
  rawResults: RawItemMeta[];
  notes: Record<string, NotesResponse["notes"]>;
  tasks: Record<string, TaskInfo>;
  itemTask: Record<string, string>;
  aiSettings: AISettings | null;
  onGenerateRaw: () => void;
  onDownloadZip: (kind: "raw" | "processed") => void;
  onChooser: (target: ChooserTarget) => void;
  onOpenReader: (itemId: string, kind: "raw" | "processed", title: string) => void;
  onProcess: (itemId: string) => void;
}

export default function RunPanel({
  style,
  setStyle,
  includeFrames,
  setIncludeFrames,
  useT1,
  setUseT1,
  running,
  selected,
  selectedDuration,
  items,
  plan,
  runErrors,
  rawResults,
  notes,
  tasks,
  itemTask,
  aiSettings,
  onGenerateRaw,
  onDownloadZip,
  onChooser,
  onOpenReader,
  onProcess,
}: RunPanelProps) {
  return (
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
        <button
          className="primary"
          onClick={() => void onGenerateRaw()}
          disabled={running || selected.size === 0}
        >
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
        {items.filter((item) => selected.has(item.id) && item.status === "needs_text").length > 0 && (
          <div className="warn-line">
            ! 有 {items.filter((item) => selected.has(item.id) && item.status === "needs_text").length}{" "}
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
            <button onClick={() => void onDownloadZip("raw")}>全部下载初稿</button>
            <button onClick={() => void onDownloadZip("processed")}>全部下载精修稿</button>
          </div>
          <ul className="note-list">
            {rawResults.map((entry) => {
              const entryNotes = notes[entry.item_id] ?? {};
              const entryTask = itemTask[entry.item_id] ? tasks[itemTask[entry.item_id]] : undefined;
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
                        onChooser({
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
                        onChooser({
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
                        onOpenReader(entry.item_id, entryNotes.processed ? "processed" : "raw", entry.title)
                      }
                    >
                      阅读/追问
                    </button>
                    {!entryNotes.processed && aiSettings?.has_key && (
                      <button disabled={busy} onClick={() => void onProcess(entry.item_id)}>
                        {busy ? "精修中…" : "AI 精修"}
                      </button>
                    )}
                    {entryTask && (
                      <span
                        className={
                          busy ? "note-task running" : entryTask.status === "error" ? "note-task error" : "note-task"
                        }
                        title={entryTask.message}
                      >
                        {busy ? "精修中…" : entryTask.status === "error" ? "精修失败" : "精修完成"}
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
  );
}
