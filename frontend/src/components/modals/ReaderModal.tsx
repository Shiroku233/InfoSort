import type { Dispatch, SetStateAction } from "react";
import type { AISettings, ChatMessage, NoteEntry } from "../../types";
import { mdToHtml } from "../../lib/markdown";
import ModalBase from "./ModalBase";

interface ReaderModalProps {
  reader: { itemId: string; kind: "raw" | "processed"; title: string };
  readerNote: NoteEntry;
  readerKey: string;
  chatLog: Record<string, ChatMessage[]>;
  chatQuote: string;
  setChatQuote: Dispatch<SetStateAction<string>>;
  selectionText: string;
  setSelectionText: Dispatch<SetStateAction<string>>;
  chatInput: string;
  setChatInput: Dispatch<SetStateAction<string>>;
  chatBusy: boolean;
  aiSettings: AISettings | null;
  onSendChat: () => void;
  onClose: () => void;
}

export default function ReaderModal({
  reader,
  readerNote,
  readerKey,
  chatLog,
  chatQuote,
  setChatQuote,
  selectionText,
  setSelectionText,
  chatInput,
  setChatInput,
  chatBusy,
  aiSettings,
  onSendChat,
  onClose,
}: ReaderModalProps) {
  return (
    <ModalBase className="reader-modal" onClose={onClose}>
      <div className="modal-head">
        <h3>{reader.title} · 追问</h3>
        <div className="row">
          <button onClick={onClose} aria-label="关闭阅读">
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
              placeholder={aiSettings?.has_key ? "针对这篇笔记提问…（Enter 发送）" : "先在设置里配置 AI 接口"}
              onChange={(event) => setChatInput(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && !event.shiftKey) {
                  event.preventDefault();
                  void onSendChat();
                }
              }}
            />
            <button
              className="primary"
              disabled={chatBusy || !chatInput.trim() || !aiSettings?.has_key}
              onClick={() => void onSendChat()}
            >
              {chatBusy ? "回答中…" : "发送"}
            </button>
          </div>
        </aside>
      </div>
    </ModalBase>
  );
}
