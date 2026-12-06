import { useState } from "react";
import type { Dispatch, SetStateAction } from "react";
import * as api from "../../api";
import type { AISettings, Settings, ToolsStatus } from "../../types";
import ModalBase from "./ModalBase";

interface SettingsModalProps {
  settings: Settings;
  aiSettings: AISettings | null;
  aiForm: { base_url: string; model: string; api_key: string; max_tokens: number };
  setAiForm: Dispatch<SetStateAction<{ base_url: string; model: string; api_key: string; max_tokens: number }>>;
  health: { version: string; items: number; data_root: string } | null;
  tools: ToolsStatus | null;
  setTools: Dispatch<SetStateAction<ToolsStatus | null>>;
  onSaveSettings: (payload: {
    output_dir?: string;
    t1_enabled?: boolean;
    export_write_file?: boolean;
  }) => void;
  onSaveAI: (payload: {
    base_url: string;
    model: string;
    api_key?: string;
    max_tokens?: number;
  }) => void;
  onOpenSetup: () => void;
  onClose: () => void;
}

export default function SettingsModal({
  settings,
  aiSettings,
  aiForm,
  setAiForm,
  health,
  tools,
  setTools,
  onSaveSettings,
  onSaveAI,
  onOpenSetup,
  onClose,
}: SettingsModalProps) {
  const toolRows = tools
    ? [
        { key: "yt_dlp", label: "yt-dlp", data: tools.yt_dlp },
        { key: "ffmpeg", label: "ffmpeg", data: tools.ffmpeg },
        { key: "ffprobe", label: "ffprobe", data: tools.ffprobe },
      ]
    : [];

  const [checkingTools, setCheckingTools] = useState(false);
  const [toolsFeedback, setToolsFeedback] = useState("");
  const [toolsFailed, setToolsFailed] = useState(false);

  async function recheckTools() {
    if (checkingTools) return;
    setCheckingTools(true);
    setToolsFeedback("");
    setToolsFailed(false);
    try {
      const next = await api.getTools();
      setTools(next);
      const found = [next.yt_dlp, next.ffmpeg, next.ffprobe].filter((tool) => tool.found).length;
      setToolsFeedback(`已重新检测：${found}/3 个工具可用。`);
    } catch (error) {
      setToolsFailed(true);
      setToolsFeedback(
        error instanceof Error ? `检测失败：${error.message}` : "检测失败：无法连接本地服务",
      );
    } finally {
      setCheckingTools(false);
    }
  }

  return (
    <ModalBase className="settings-modal" onClose={onClose}>
      <div className="modal-head">
        <h3>设置</h3>
        <div className="row">
          <button onClick={onClose} aria-label="关闭设置">
            ×
          </button>
        </div>
      </div>
      <div className="settings-body">
        <div className="settings-section">
          <h3>输出与下载</h3>
          <label className="field block">
            输出目录（勾选“同时保存”时写入）
            <input
              defaultValue={settings.output_dir}
              onBlur={(event) => void onSaveSettings({ output_dir: event.target.value })}
            />
          </label>
          <label className="checkbox">
            <input
              type="checkbox"
              checked={settings.export_write_file ?? false}
              onChange={(event) => void onSaveSettings({ export_write_file: event.target.checked })}
            />
            下载时同时保存到这个目录（默认只走浏览器下载）
          </label>
        </div>
        <div className="settings-section">
          <h3>本地模型</h3>
          <label className="checkbox">
            <input
              type="checkbox"
              checked={settings.t1_enabled}
              onChange={(event) => void onSaveSettings({ t1_enabled: event.target.checked })}
            />
            Ollama：{settings.t1_model ?? "qwen2.5:7b"}（不可用时自动降级为抽取式）
          </label>
        </div>

        <div className="settings-section">
          <h3>外部工具（补文字 / 截取画面需要）</h3>
          <p className="hint">InfoSort 不打包这些工具；只检测本机是否可用。装好后重启 InfoSort。</p>
          {toolRows.length === 0 ? (
            <p className="hint">检测中…</p>
          ) : (
            <div className="tool-list">
              {toolRows.map((row) => (
                <div key={row.key} className="tool-row">
                  <span className={`tool-status ${row.data.found ? "ok" : "missing"}`}>
                    {row.data.found ? "✓" : "✗"}
                  </span>
                  <strong>{row.label}</strong>
                  <span className="tool-version" title={row.data.path}>
                    {row.data.found ? row.data.version || row.data.path : "未找到"}
                  </span>
                </div>
              ))}
            </div>
          )}
          <div className="row">
            <button onClick={() => void recheckTools()} disabled={checkingTools}>
              {checkingTools ? "检测中…" : "重新检测"}
            </button>
            {toolsFeedback && (
              <span className={toolsFailed ? "hint error-line" : "hint"} role="status">
                {toolsFeedback}
              </span>
            )}
          </div>
          {tools && (
            <pre className="tool-hint">
              {tools.hints.yt_dlp}
              {"\n"}
              {tools.hints.ffmpeg}
              {"\n"}
              {tools.hints.restart}
            </pre>
          )}
        </div>

        <div className="settings-section">
          <h3>AI 接口（可选，OpenAI 兼容）</h3>
          <p className="hint">
            填任意兼容 <code>/chat/completions</code> 的服务（DeepSeek / OpenAI / Moonshot / 本地 vLLM）。
            只有点「AI 精修」时才会发送，初稿与精修稿都缓存在本次运行中。
          </p>
          <label className="field block">
            Base URL
            <input
              value={aiForm.base_url}
              placeholder="https://api.deepseek.com/v1"
              onChange={(event) => setAiForm({ ...aiForm, base_url: event.target.value })}
            />
          </label>
          <label className="field block">
            模型名
            <input
              value={aiForm.model}
              placeholder="deepseek-chat"
              onChange={(event) => setAiForm({ ...aiForm, model: event.target.value })}
            />
          </label>
          <label className="field block">
            最大输出 tokens（0 = 不设限，交给服务商默认；推理模型建议 8000+）
            <input
              type="number"
              min={0}
              max={32000}
              value={aiForm.max_tokens}
              onChange={(event) => setAiForm({ ...aiForm, max_tokens: Number(event.target.value) || 0 })}
            />
          </label>
          <label className="field block">
            API Key（本地保存；留空表示不修改）
            <input
              type="password"
              value={aiForm.api_key}
              placeholder={aiSettings?.has_key ? "已配置，留空保持不变" : "sk-…"}
              onChange={(event) => setAiForm({ ...aiForm, api_key: event.target.value })}
            />
          </label>
          <div className="row">
            <button
              className="primary"
              onClick={() =>
                void onSaveAI({
                  base_url: aiForm.base_url,
                  model: aiForm.model,
                  max_tokens: aiForm.max_tokens,
                  api_key: aiForm.api_key || undefined,
                })
              }
            >
              保存 AI 接口设置
            </button>
            <span className="hint">
              {aiSettings?.has_key ? "Key 已配置" : "Key 未配置"}
              {aiSettings?.key_from_env ? "（来自环境变量）" : ""}
            </span>
          </div>
        </div>

        <div className="settings-section">
          <h3>限制</h3>
          <ul className="limit-list">
            <li>单次 ≤20 条、总时长 ≤120 分钟、单条 ≤90 分钟（超过不处理，网课请按 P 导入）</li>
            <li>单条正文 ≤24,000 字；每日运行 ≤10 次；本地模型 ≤40 次/运行</li>
            <li>下载不覆盖本地文件；会话缓存停止服务后清空</li>
          </ul>
        </div>
        <p className="hint">
          数据目录：{health?.data_root ?? "—"}（版本 {health?.version ?? "—"}）
        </p>
        <div className="row">
          <button onClick={onOpenSetup}>准备检查</button>
          <span className="hint">查看还缺哪些可选工具，以及怎么装。</span>
        </div>
      </div>
    </ModalBase>
  );
}
