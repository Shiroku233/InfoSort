import type { Dispatch, SetStateAction } from "react";
import type { Item, TaskInfo } from "../types";
import { STATUS_LABEL } from "../lib/labels";

interface LibraryPanelProps {
  queryDraft: string;
  setQueryDraft: Dispatch<SetStateAction<string>>;
  setQuery: Dispatch<SetStateAction<string>>;
  platform: string;
  setPlatform: Dispatch<SetStateAction<string>>;
  status: string;
  setStatus: Dispatch<SetStateAction<string>>;
  items: Item[];
  selected: Set<string>;
  setSelected: Dispatch<SetStateAction<Set<string>>>;
  loading: boolean;
  tasks: Record<string, TaskInfo>;
  itemTask: Record<string, string>;
  onSelectAllVisible: () => void;
  onToggleAllVisible: () => void;
  onToggle: (id: string) => void;
  onOpenItemReader: (item: Item) => void;
  onMaterial: (kind: "asr" | "frames", item: Item) => void;
  onDeleteItem: (item: Item) => void;
  onGoRun: () => void;
}

export default function LibraryPanel({
  queryDraft,
  setQueryDraft,
  setQuery,
  platform,
  setPlatform,
  status,
  setStatus,
  items,
  selected,
  setSelected,
  loading,
  tasks,
  itemTask,
  onSelectAllVisible,
  onToggleAllVisible,
  onToggle,
  onOpenItemReader,
  onMaterial,
  onDeleteItem,
  onGoRun,
}: LibraryPanelProps) {
  function selectable(item: Item): boolean {
    const taskId = itemTask[item.id];
    return !(taskId && tasks[taskId]?.status === "running");
  }

  return (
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
          显示 {items.length} 条 · 已选 {selected.size} 条
        </span>
        <span className="spacer" />
        <button onClick={onSelectAllVisible} disabled={items.length === 0}>
          全选当前
        </button>
        <button onClick={() => setSelected(new Set())} disabled={selected.size === 0}>
          清空选择
        </button>
        <button className="primary" disabled={selected.size === 0} onClick={onGoRun}>
          去运行
        </button>
      </div>

      <table>
        <thead>
          <tr>
            <th className="check">
              <input
                type="checkbox"
                checked={
                  items.some((item) => selectable(item)) &&
                  items.filter((item) => selectable(item)).every((item) => selected.has(item.id))
                }
                onChange={onToggleAllVisible}
                aria-label="全选当前列表"
              />
            </th>
            <th>标题</th>
            <th>平台</th>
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
                    disabled={busy}
                    onChange={() => onToggle(item.id)}
                    title={busy ? "转写/截帧进行中，完成后再选择运行" : undefined}
                  />
                </td>
                <td className="ellipsis" title={item.title}>
                  {item.title || "（无标题）"}
                </td>
                <td>{item.platform}</td>
                <td>{item.chars}</td>
                <td>
                  <span className={`status ${item.status}`}>{STATUS_LABEL[item.status] ?? item.status}</span>
                </td>
                <td className="row-actions">
                  <button
                    disabled={!item.notes || item.notes.length === 0}
                    onClick={() => void onOpenItemReader(item)}
                    title={item.notes && item.notes.length > 0 ? "打开笔记，右侧追问" : "先生成初稿，才能追问"}
                  >
                    阅读/追问
                  </button>
                  <button
                    disabled={busy || tooLong || item.status !== "needs_text"}
                    onClick={() => void onMaterial("asr", item)}
                    title={tooLong ? "超过 90 分钟，按边界不处理" : "下载音频并本地转写（需要 yt-dlp 与 faster-whisper）"}
                  >
                    {item.status === "needs_text" ? "补文字" : "已有文字"}
                  </button>
                  <button
                    disabled={busy || !item.url || item.frames > 0 || tooLong}
                    onClick={() => void onMaterial("frames", item)}
                    title={
                      tooLong
                        ? "超过 90 分钟，按边界不处理"
                        : "按视频时长自动选 3–8 个时间点截图；有字幕时优先转折/结论/数字句"
                    }
                  >
                    {item.frames > 0 ? `已截 ${item.frames} 张` : "截取画面"}
                  </button>
                  <button
                    disabled={busy}
                    onClick={() => onDeleteItem(item)}
                    title="删除条目、字幕、笔记和已截画面；不删除本地源视频"
                  >
                    删除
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
              <td colSpan={6} className="empty">
                {loading ? "加载中…" : "（空）先导入导出文件，或换个筛选条件"}
              </td>
            </tr>
          )}
        </tbody>
      </table>
    </section>
  );
}
