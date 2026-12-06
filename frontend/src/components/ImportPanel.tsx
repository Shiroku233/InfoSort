import type { Dispatch, RefObject, SetStateAction } from "react";
import type { Preview } from "../types";
import { formatDuration } from "../lib/format";

interface ImportPanelProps {
  importPath: string;
  setImportPath: Dispatch<SetStateAction<string>>;
  preview: Preview | null;
  selectedPreview: Set<number>;
  setSelectedPreview: Dispatch<SetStateAction<Set<number>>>;
  importing: boolean;
  dragActive: boolean;
  setDragActive: Dispatch<SetStateAction<boolean>>;
  fileInput: RefObject<HTMLInputElement | null>;
  folderInput: RefObject<HTMLInputElement | null>;
  handlePreview: () => void;
  handleUpload: (files: File[]) => void;
  handleImport: () => void;
}

export default function ImportPanel({
  importPath,
  setImportPath,
  preview,
  selectedPreview,
  setSelectedPreview,
  importing,
  dragActive,
  setDragActive,
  fileInput,
  folderInput,
  handlePreview,
  handleUpload,
  handleImport,
}: ImportPanelProps) {
  return (
    <section className="card">
      <h2>导入已有内容</h2>
      <p className="hint">
        选择你已经导出到本机的文件或文件夹；只读取，不登录、不采集。
        导入后会自动给缺文字的条目排队转写。
      </p>
      <div className="import-cards">
        {[
          {
            title: "B 站收藏夹",
            tag: "BiliShelf · JSON / CSV",
            desc: "用 BiliShelf 浏览器扩展导出收藏夹，收藏夹名会一起带入。",
            example: "D:\\Exports\\bilibili",
          },
          {
            title: "yt-dlp 下载目录",
            tag: "info.json + 字幕",
            desc: "视频下载工具 yt-dlp 保存的文件夹，里面有 info.json 和 vtt/srt 字幕。",
            example: "D:\\Exports\\yt-dlp",
          },
          {
            title: "网页 Markdown",
            tag: "MarkDownload · .md",
            desc: "知乎、网页文章：用 MarkDownload 插件保存成 .md。",
            example: "D:\\Exports\\zhihu",
          },
        ].map((card) => (
          <button key={card.title} className="import-card" onClick={() => setImportPath(card.example)}>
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
          <button type="button" onClick={() => folderInput.current?.click()} disabled={importing}>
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
          placeholder="例如 D:\\Exports\\bilibili 或 D:\\Exports\\collection.json"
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
                  preview.items.length > 0 && preview.items.every((item) => selectedPreview.has(item.index))
                }
                onChange={(event) =>
                  setSelectedPreview(
                    event.target.checked ? new Set(preview.items.map((item) => item.index)) : new Set(),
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
  );
}
