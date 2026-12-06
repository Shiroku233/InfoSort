import { useEffect, useRef, useState } from "react";
import * as api from "../api";
import type { Item, TaskInfo } from "../types";

interface UseTaskCenterOptions {
  notify: (kind: "info" | "error" | "ok", text: string) => void;
  showError: (error: unknown) => void;
  refreshItems: () => Promise<void>;
  refreshStats: () => Promise<void>;
  refreshNotes: (itemId: string) => Promise<void>;
}

export default function useTaskCenter({
  notify,
  showError,
  refreshItems,
  refreshStats,
  refreshNotes,
}: UseTaskCenterOptions) {
  const [tasks, setTasks] = useState<Record<string, TaskInfo>>({});
  const [itemTask, setItemTask] = useState<Record<string, string>>({});
  const notified = useRef<Set<string>>(new Set());

  useEffect(() => {
    const running = Object.values(tasks).filter((task) => task.status === "running");
    if (running.length === 0) return;
    const timer = window.setInterval(async () => {
      const updates = await Promise.all(running.map((task) => api.getTask(task.id).catch(() => null)));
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
  }, [tasks, notify, refreshItems, refreshStats, refreshNotes]);

  async function handleProcess(itemId: string) {
    try {
      const task = await api.processNote(itemId);
      setTasks((current) => ({ ...current, [task.id]: task }));
      setItemTask((current) => ({ ...current, [itemId]: task.id }));
    } catch (error) {
      showError(error);
    }
  }

  async function handleMaterial(kind: "asr" | "frames", item: Item) {
    try {
      const task = kind === "asr" ? await api.startAsr(item.id) : await api.startFrames(item.id);
      setTasks((current) => ({ ...current, [task.id]: task }));
      setItemTask((current) => ({ ...current, [item.id]: task.id }));
      notify(
        "info",
        kind === "asr"
          ? `开始给《${item.title}》补文字（后台）；可先去「运行」页，完成后会自动刷新。`
          : `开始给《${item.title}》抽关键画面（后台）；可先去「运行」页，完成后会自动刷新。`,
      );
    } catch (error) {
      showError(error);
    }
  }

  return { tasks, setTasks, itemTask, setItemTask, handleProcess, handleMaterial };
}
