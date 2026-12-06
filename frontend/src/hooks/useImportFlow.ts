import { useRef, useState } from "react";
import type { Dispatch, SetStateAction } from "react";
import * as api from "../api";
import type { Preview, TaskInfo } from "../types";
import type { Tab } from "../components/TabNav";

interface UseImportFlowOptions {
  notify: (kind: "info" | "error" | "ok", text: string) => void;
  showError: (error: unknown) => void;
  refreshItems: () => Promise<void>;
  refreshStats: () => Promise<void>;
  setTasks: Dispatch<SetStateAction<Record<string, TaskInfo>>>;
  setItemTask: Dispatch<SetStateAction<Record<string, string>>>;
  setTab: Dispatch<SetStateAction<Tab>>;
}

export default function useImportFlow({
  notify,
  showError,
  refreshItems,
  refreshStats,
  setTasks,
  setItemTask,
  setTab,
}: UseImportFlowOptions) {
  const [importPath, setImportPath] = useState("");
  const [preview, setPreview] = useState<Preview | null>(null);
  const [selectedPreview, setSelectedPreview] = useState<Set<number>>(new Set());
  const [importing, setImporting] = useState(false);
  const [dragActive, setDragActive] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const folderInput = useRef<HTMLInputElement>(null);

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
      const data = await api.importPath(importPath.trim(), preview ? Array.from(selectedPreview) : undefined);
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

  return {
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
  };
}
