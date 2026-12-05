export type Style = "brief" | "standard" | "digest";

export interface Item {
  id: string;
  title: string;
  platform: string;
  url: string;
  author: string;
  duration_sec: number | null;
  duration_text: string;
  status: string;
  collection_id: string | null;
  published_at: string | null;
  chars: number;
  frames: number;
  notes?: string[];
}

export interface PreviewItem {
  index: number;
  platform: string;
  title: string;
  url: string;
  author: string;
  duration_sec: number | null;
  collection: string | null;
  content_type: string;
  chars: number;
  segments: number;
}

export interface Preview {
  path: string;
  source_tool: string;
  files: number;
  total: number;
  items: PreviewItem[];
  warnings: string[];
}

export interface Estimate {
  count: number;
  total_duration_sec: number;
  chunked_items: number;
  chunks: number;
  llm_calls: number;
  est_seconds: number;
  output_files: number;
}

export interface Decision {
  ok: boolean;
  needs_confirm: boolean;
  errors: string[];
  warnings: string[];
}

export interface RunResult {
  run_id: string;
  paths: string[];
  elapsed_ms: number;
  count: number;
  t1_available?: boolean;
  t1_used?: number;
  t1_fallback?: number;
}

export interface Settings {
  output_dir: string;
  t1_enabled: boolean;
  export_write_file?: boolean;
  t1_model?: string;
  ollama_url?: string;
  policy: Record<string, unknown>;
}

export interface TaskInfo {
  id: string;
  kind: "asr" | "frames" | "process";
  item_id: string;
  title: string;
  status: "running" | "done" | "error";
  message: string;
  result: unknown;
  created_at: string;
}

export interface NoteEntry {
  content: string;
  meta: Record<string, unknown>;
  updated_at: string;
}

export interface NotesResponse {
  item_id: string;
  notes: Record<string, NoteEntry>;
}

export interface RawItemMeta {
  item_id: string;
  title: string;
  style: string;
  model: string;
  engine: string;
  t1_fallback: boolean;
  llm_calls: number;
  frames: number;
  created_at: string;
}

export interface AISettings {
  base_url: string;
  model: string;
  max_tokens: number;
  has_key: boolean;
  key_from_env: boolean;
}

export interface ToolStatus {
  found: boolean;
  path: string;
  version: string;
}

export interface ToolsStatus {
  yt_dlp: ToolStatus;
  ffmpeg: ToolStatus;
  ffprobe: ToolStatus;
  hints: Record<string, string>;
}

export interface SetupItem {
  key: string;
  label: string;
  required: boolean;
  ok: boolean;
  detail: string;
  guide: string;
}

export interface SetupStatus {
  items: SetupItem[];
  missing: number;
  core_ready: boolean;
  note: string;
}

export interface ChatMessage {
  role: "user" | "assistant";
  content: string;
}

export interface Stats {
  total: number;
  by_status: Record<string, number>;
  by_platform: Record<string, number>;
}

export class ApiError extends Error {
  status: number;
  detail: unknown;

  constructor(status: number, message: string, detail: unknown) {
    super(message);
    this.status = status;
    this.detail = detail;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      ...init,
      headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    });
  } catch {
    throw new ApiError(
      0,
      "连不上本地服务：请确认 InfoSort 还在运行（双击 dist\\InfoSort\\InfoSort.exe，或运行 " +
        "uv run python -m infosort serve），并且地址栏是 http://127.0.0.1:8765" +
        "（不要直接双击 frontend/dist/index.html）。",
      null,
    );
  }
  const text = await response.text();
  let data: { detail?: unknown } | null = null;
  try {
    data = text ? (JSON.parse(text) as { detail?: unknown }) : null;
  } catch {
    data = { detail: text.slice(0, 300) };
  }
  if (!response.ok) {
    const detail = data?.detail;
    const message = typeof detail === "string" ? detail : JSON.stringify(detail ?? data);
    throw new ApiError(response.status, message, detail);
  }
  return data as T;
}

export function health() {
  return request<{ ok: boolean; version: string; items: number; data_root: string }>("/api/health");
}

export function stats() {
  return request<Stats>("/api/stats");
}

export function listItems(params: {
  query?: string;
  platform?: string;
  status?: string;
  limit?: number;
}) {
  const search = new URLSearchParams();
  if (params.query) search.set("query", params.query);
  if (params.platform) search.set("platform", params.platform);
  if (params.status) search.set("status", params.status);
  search.set("limit", String(params.limit ?? 100));
  return request<{ items: Item[]; count: number }>(`/api/items?${search.toString()}`);
}

export function previewImport(path: string) {
  return request<Preview>("/api/import/preview", {
    method: "POST",
    body: JSON.stringify({ path }),
  });
}

export function importPath(path: string, selected?: number[]) {
  return request<{
    batch_id: string;
    total: number;
    created: number;
    skipped: number;
    needs_text: number;
    needs_review: number;
    warnings: string[];
    asr_tasks: TaskInfo[];
  }>("/api/import", { method: "POST", body: JSON.stringify({ path, selected }) });
}

export function estimate(itemIds: string[], style: Style, t1: boolean) {
  return request<{ estimate: Estimate; decision: Decision; duration_text: string }>(
    "/api/estimate",
    { method: "POST", body: JSON.stringify({ item_ids: itemIds, style, t1 }) },
  );
}

export function runSummaries(
  itemIds: string[],
  style: Style,
  theme: string | null,
  t1: boolean,
  confirm: boolean,
) {
  return request<RunResult>("/api/runs", {
    method: "POST",
    body: JSON.stringify({ item_ids: itemIds, style, theme, t1, confirm }),
  });
}

export function getSettings() {
  return request<Settings>("/api/settings");
}

export function saveSettings(payload: { output_dir?: string; t1_enabled?: boolean }) {
  return request<Settings>("/api/settings", { method: "PUT", body: JSON.stringify(payload) });
}

export function startAsr(itemId: string, force = false) {
  return request<TaskInfo>("/api/tasks/asr", {
    method: "POST",
    body: JSON.stringify({ item_id: itemId, force }),
  });
}

export function startFrames(itemId: string, count = 4) {
  return request<TaskInfo>("/api/tasks/frames", {
    method: "POST",
    body: JSON.stringify({ item_id: itemId, count }),
  });
}

export function getTask(taskId: string) {
  return request<TaskInfo>(`/api/tasks/${taskId}`);
}

export function uploadImport(files: File[], paths: string[]) {
  const form = new FormData();
  files.forEach((file) => form.append("files", file, file.name));
  form.append("paths", JSON.stringify(paths));
  return fetch("/api/import/upload", { method: "POST", body: form }).then(async (response) => {
    const text = await response.text();
    let data: unknown = null;
    try {
      data = text ? JSON.parse(text) : null;
    } catch {
      data = { detail: text.slice(0, 300) };
    }
    if (!response.ok) {
      const detail = (data as { detail?: unknown } | null)?.detail;
      throw new ApiError(response.status, typeof detail === "string" ? detail : "上传导入失败", detail);
    }
    return data as {
      batch_id: string;
      total: number;
      created: number;
      skipped: number;
      needs_text: number;
      needs_review: number;
      warnings: string[];
      asr_tasks: TaskInfo[];
    };
  });
}

export function generateRaw(payload: {
  item_ids: string[];
  style: Style;
  t1: boolean;
  include_frames: boolean;
}) {
  return request<{ items: RawItemMeta[]; errors: string[] }>("/api/raw", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getNotes(itemId: string) {
  return request<NotesResponse>(`/api/notes/${itemId}`);
}

export function processNote(itemId: string, includeTranscript = true) {
  return request<TaskInfo>(`/api/notes/${itemId}/process`, {
    method: "POST",
    body: JSON.stringify({ include_transcript: includeTranscript }),
  });
}

export function exportNote(itemId: string, kind: "raw" | "processed") {
  return request<{ item_id: string; kind: string; path: string }>(
    `/api/notes/${itemId}/export`,
    { method: "POST", body: JSON.stringify({ kind }) },
  );
}

export function getAISettings() {
  return request<AISettings>("/api/ai/settings");
}

export function getTools() {
  return request<ToolsStatus>("/api/tools");
}

export function getSetup() {
  return request<SetupStatus>("/api/setup");
}

export function saveAISettings(payload: {
  base_url: string;
  model: string;
  api_key?: string;
  max_tokens?: number;
}) {
  return request<AISettings>("/api/ai/settings", {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export function chat(payload: {
  item_id: string;
  kind: "raw" | "processed";
  messages: ChatMessage[];
  quote: string;
}) {
  return request<{ answer: string; model: string }>("/api/chat", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}
