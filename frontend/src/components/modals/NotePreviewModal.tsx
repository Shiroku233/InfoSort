import { mdToHtml } from "../../lib/markdown";
import ModalBase from "./ModalBase";

interface NotePreviewModalProps {
  notePreview: { itemId: string; kind: "raw" | "processed"; title: string; markdown: string };
  onOpenReader: (itemId: string, kind: "raw" | "processed", title: string) => void;
  onClose: () => void;
}

export default function NotePreviewModal({ notePreview, onOpenReader, onClose }: NotePreviewModalProps) {
  return (
    <ModalBase onClose={onClose}>
      <div className="modal-head">
        <h3>
          {notePreview.title} · {notePreview.kind === "raw" ? "初稿" : "精修稿"}
        </h3>
        <div className="row">
          <button
            onClick={() => {
              const target = notePreview;
              onClose();
              onOpenReader(target.itemId, target.kind, target.title);
            }}
          >
            阅读/追问
          </button>
          <button onClick={() => void navigator.clipboard?.writeText(notePreview.markdown)}>
            复制 Markdown
          </button>
          <button onClick={onClose} aria-label="关闭预览">
            ×
          </button>
        </div>
      </div>
      <div className="markdown-body" dangerouslySetInnerHTML={{ __html: mdToHtml(notePreview.markdown) }} />
    </ModalBase>
  );
}
