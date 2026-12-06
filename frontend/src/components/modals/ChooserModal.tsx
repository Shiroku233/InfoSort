import type { AISettings, NoteEntry } from "../../types";
import ModalBase from "./ModalBase";

interface ChooserModalProps {
  chooser: { itemId: string; title: string; mode: "download" | "preview" };
  chooserNotes: Record<string, NoteEntry>;
  aiSettings: AISettings | null;
  onClose: () => void;
  onDownloadNote: (itemId: string, kind: "raw" | "processed") => void;
  onShowPreview: (itemId: string, kind: "raw" | "processed") => void;
  onProcess: (itemId: string) => void;
}

export default function ChooserModal({
  chooser,
  chooserNotes,
  aiSettings,
  onClose,
  onDownloadNote,
  onShowPreview,
  onProcess,
}: ChooserModalProps) {
  return (
    <ModalBase className="chooser-modal" onClose={onClose}>
      <div className="modal-head">
        <h3>
          {chooser.mode === "download" ? "导出" : "预览"} · {chooser.title}
        </h3>
        <button onClick={onClose} aria-label="关闭选择">
          ×
        </button>
      </div>
      <div className="version-list">
        <button
          disabled={!chooserNotes.raw}
          onClick={() => {
            const target = chooser;
            onClose();
            if (target.mode === "download") void onDownloadNote(target.itemId, "raw");
            else onShowPreview(target.itemId, "raw");
          }}
        >
          <strong>初稿</strong>
          <span>本地生成，未经 AI 精修；快、免费</span>
        </button>
        <button
          disabled={!chooserNotes.processed}
          onClick={() => {
            const target = chooser;
            onClose();
            if (target.mode === "download") void onDownloadNote(target.itemId, "processed");
            else onShowPreview(target.itemId, "processed");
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
              onClose();
              void onProcess(itemId);
            }}
          >
            重新精修
          </button>
          <span className="hint">重新调用 AI，会覆盖当前精修稿</span>
        </div>
      )}
    </ModalBase>
  );
}
