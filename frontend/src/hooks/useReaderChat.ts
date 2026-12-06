import { useState } from "react";
import * as api from "../api";
import type { ChatMessage, Item } from "../types";

interface UseReaderChatOptions {
  notify: (kind: "info" | "error" | "ok", text: string) => void;
  showError: (error: unknown) => void;
  refreshNotes: (itemId: string) => Promise<void>;
}

export default function useReaderChat({ notify, showError, refreshNotes }: UseReaderChatOptions) {
  const [reader, setReader] = useState<{
    itemId: string;
    kind: "raw" | "processed";
    title: string;
  } | null>(null);
  const [chatLog, setChatLog] = useState<Record<string, ChatMessage[]>>({});
  const [chatQuote, setChatQuote] = useState("");
  const [selectionText, setSelectionText] = useState("");
  const [chatInput, setChatInput] = useState("");
  const [chatBusy, setChatBusy] = useState(false);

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

  return {
    reader,
    setReader,
    chatLog,
    chatQuote,
    setChatQuote,
    selectionText,
    setSelectionText,
    chatInput,
    setChatInput,
    chatBusy,
    openReader,
    openItemReader,
    sendChat,
  };
}
