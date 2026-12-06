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
  kind: "asr" | "frames" | "process" | "install";
  item_id: string;
  title: string;
  status: "running" | "done" | "error";
  message: string;
  progress?: number | null;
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

export type InstallComponent = "yt-dlp" | "ffmpeg" | "whisper" | "ollama" | "ollama-model";

export interface SetupStatus {
  items: SetupItem[];
  missing: number;
  core_ready: boolean;
  note: string;
  checked_at: string;
  asr_engine: boolean;
  ollama_installed: boolean;
  ollama_running: boolean;
  ollama_model_ready: boolean;
  t1_model: string;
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
