import type { AISettings, Stats } from "../types";

interface TopBarProps {
  health: { version: string; items: number; data_root: string } | null;
  stats: Stats | null;
  t1: boolean;
  aiSettings: AISettings | null;
}

export default function TopBar({ health, stats, t1, aiSettings }: TopBarProps) {
  return (
    <header className="topbar">
      <div>
        <div className="brand">
          <span className="brand-mark">IS</span>
          <div>
            <h1>InfoSort</h1>
            <p className="subtitle">把已收藏的视频/文章，变成可编辑、可检索、可引用的 Markdown。</p>
          </div>
        </div>
        <p className="meta-line">数据目录：{health?.data_root ?? "—"} · v{health?.version ?? "—"}</p>
      </div>
      <div className="badges">
        <span className="badge">条目 <strong>{stats?.total ?? health?.items ?? 0}</strong></span>
        <span className="badge">有文字 <strong>{stats?.by_status?.ready ?? 0}</strong></span>
        <span className="badge">缺文字 <strong>{stats?.by_status?.needs_text ?? 0}</strong></span>
        <span className={`badge ${t1 ? "accent" : ""}`}>本地模型 {t1 ? "开" : "关"}</span>
        <span className={`badge ${aiSettings?.has_key ? "accent" : ""}`}>
          AI {aiSettings?.has_key ? "已配" : "未配"}
        </span>
      </div>
    </header>
  );
}
