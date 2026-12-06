import type { Style } from "../types";

export const STYLE_LABEL: Record<Style, string> = {
  brief: "简明 · 约 300–800 字",
  standard: "标准 · 完整提纲",
  digest: "汇总 · 多条合并",
};

export const STATUS_LABEL: Record<string, string> = {
  ready: "有文字",
  needs_text: "缺字幕",
  needs_review: "待核对",
  summarized: "已导出",
  archived: "已归档",
};
