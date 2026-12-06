import { useEffect, useState } from "react";
import type { Dispatch, SetStateAction } from "react";
import * as api from "../../api";
import type { InstallComponent, SetupStatus, TaskInfo } from "../../types";
import ModalBase from "./ModalBase";

interface SetupModalProps {
  setup: SetupStatus;
  setSetup: Dispatch<SetStateAction<SetupStatus | null>>;
  onClose: () => void;
}

interface InstallAction {
  component: InstallComponent;
  label: string;
  note: string;
  size?: string;
}

export default function SetupModal({ setup, setSetup, onClose }: SetupModalProps) {
  const [checking, setChecking] = useState(false);
  const [feedback, setFeedback] = useState("");
  const [failed, setFailed] = useState(false);
  const [installTask, setInstallTask] = useState<TaskInfo | null>(null);
  const [installError, setInstallError] = useState("");

  const busy = installTask?.status === "running";
  const item = (key: string) => setup.items.find((entry) => entry.key === key);
  const actions: InstallAction[] = [];
  if (item("yt_dlp") && !item("yt_dlp")?.ok) {
    actions.push({
      component: "yt-dlp",
      label: "安装 yt-dlp",
      note: "补文字 / 下载音频",
      size: "约 24 MB",
    });
  }
  if (item("ffmpeg") && !item("ffmpeg")?.ok) {
    actions.push({
      component: "ffmpeg",
      label: "安装 ffmpeg",
      note: "截取关键画面",
      size: "约 200 MB",
    });
  }
  if (setup.asr_engine && item("asr") && !item("asr")?.ok) {
    actions.push({
      component: "whisper",
      label: "下载语音模型",
      note: "无字幕视频转写（medium）",
      size: "约 1.5 GB",
    });
  }
  if (!setup.ollama_running) {
    actions.push({
      component: "ollama",
      label: setup.ollama_installed ? "启动 Ollama" : "安装 Ollama",
      note: "本地模型 T1",
      size: setup.ollama_installed ? undefined : "约 2 GB",
    });
  } else if (!setup.ollama_model_ready) {
    actions.push({
      component: "ollama-model",
      label: `下载 ${setup.t1_model || "qwen2.5:7b"}`,
      note: "T1 默认模型",
      size: "约 4.5 GB",
    });
  }

  // 打开弹窗时刷新一次状态，并接上仍在进行的安装任务（关掉弹窗后任务会继续）
  useEffect(() => {
    let cancelled = false;
    api
      .getSetup()
      .then((next) => {
        if (!cancelled) setSetup(next);
      })
      .catch(() => undefined);
    api
      .listTasks()
      .then(({ items }) => {
        if (cancelled) return;
        const running = items.find((task) => task.kind === "install" && task.status === "running");
        if (running) setInstallTask(running);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [setSetup]);

  const activeId = installTask?.status === "running" ? installTask.id : null;

  useEffect(() => {
    if (!activeId) return;
    const timer = window.setInterval(async () => {
      try {
        const next = await api.getTask(activeId);
        setInstallTask(next);
        if (next.status !== "running") {
          const refreshed = await api.getSetup();
          setSetup(refreshed);
          setFailed(next.status === "error");
          setFeedback(
            next.status === "done"
              ? `安装完成（${refreshed.checked_at}），已重新检测。`
              : `安装失败：${next.message}`,
          );
        }
      } catch {
        // 下一次轮询继续
      }
    }, 1000);
    return () => window.clearInterval(timer);
  }, [activeId, setSetup]);

  async function recheck() {
    if (checking) return;
    setChecking(true);
    setFeedback("");
    setFailed(false);
    try {
      const next = await api.getSetup();
      setSetup(next);
      const ollama = next.items.find((entry) => entry.key === "ollama");
      setFeedback(
        `已重新检测（${next.checked_at}）：Ollama ${
          ollama?.ok ? "已连接" : "仍未连接，初稿会自动改用抽取式"
        }。`,
      );
    } catch (error) {
      setFailed(true);
      setFeedback(
        error instanceof Error ? `检测失败：${error.message}` : "检测失败：无法连接本地服务",
      );
    } finally {
      setChecking(false);
    }
  }

  async function install(component: InstallComponent) {
    if (busy) return;
    setInstallError("");
    setFeedback("");
    setFailed(false);
    try {
      setInstallTask(await api.installComponent(component));
    } catch (error) {
      setInstallError(
        error instanceof Error ? `启动安装失败：${error.message}` : "启动安装失败：无法连接本地服务",
      );
    }
  }

  return (
    <ModalBase className="setup-modal" onClose={onClose}>
      <div className="modal-head">
        <h3>准备检查</h3>
        <button onClick={onClose} aria-label="关闭准备检查">
          ×
        </button>
      </div>
      <div className="setup-body">
        <p className="hint">{setup.note}</p>
        <div className="setup-list">
          {setup.items.map((entry) => (
            <div key={entry.key} className="setup-item">
              <span className={`tool-status ${entry.ok ? "ok" : "missing"}`}>
                {entry.ok ? "✓" : "✗"}
              </span>
              <div className="setup-text">
                <strong>{entry.label}</strong>
                <span>{entry.detail}</span>
                {!entry.ok && <code>{entry.guide}</code>}
              </div>
            </div>
          ))}
        </div>

        <div className="settings-section">
          <h3>一键安装可选组件</h3>
          {actions.length === 0 ? (
            <p className="hint">可选组件都已就绪，可以开始用了。</p>
          ) : (
            <>
              <p className="hint">
                全部装齐约 8 GB 下载（yt-dlp、ffmpeg、语音模型、Ollama 与 qwen 模型）。
                安装期间可以关闭本窗口，后台会继续下载；下次打开会接上进度。
              </p>
              <div className="install-list">
                {actions.map((action) => (
                  <div key={action.component} className="install-row">
                    <div className="install-text">
                      <strong>{action.label}</strong>
                      <span className="hint">
                        {action.note}
                        {action.size ? ` · ${action.size}` : ""}
                      </span>
                    </div>
                    <button onClick={() => void install(action.component)} disabled={busy}>
                      {busy && installTask?.item_id === action.component ? "进行中…" : "安装"}
                    </button>
                  </div>
                ))}
              </div>
            </>
          )}
          {!setup.asr_engine && (
            <p className="hint">
              当前版本没有内置语音转写引擎；源码运行请先执行 <code>uv sync --extra asr</code>。
            </p>
          )}
          {installTask && (
            <div className="install-progress">
              <div className="row">
                <strong>{installTask.title}</strong>
                <span className="spacer" />
                <span className="hint">
                  {installTask.status === "running"
                    ? "进行中"
                    : installTask.status === "done"
                      ? "完成"
                      : "失败"}
                </span>
              </div>
              <progress max={100} value={installTask.progress ?? 0} />
              <p
                className={installTask.status === "error" ? "hint error-line" : "hint"}
                role="status"
              >
                {installTask.message || "准备中…"}
              </p>
            </div>
          )}
          {installError && (
            <p className="error-line" role="status">
              {installError}
            </p>
          )}
        </div>

        <div className="settings-section">
          <h3>浏览器插件（导入来源）</h3>
          <p className="hint">
            在 Chrome 应用商店搜索安装：<strong>BiliShelf</strong>（B 站收藏夹导出）、
            <strong>MarkDownload</strong>（知乎/网页保存 Markdown）。
          </p>
        </div>
        <div className="row">
          <button onClick={() => void recheck()} disabled={checking || busy}>
            {checking ? "检测中…" : "重新检测"}
          </button>
          <span className="hint">上次检测：{setup.checked_at}</span>
        </div>
        {feedback && (
          <p className={failed ? "error-line" : "hint"} role="status">
            {feedback}
          </p>
        )}
        <p className="hint">
          刚启动 Ollama 时，等几秒再点「重新检测」；连不上也不影响初稿（自动降级为抽取式 T0）。
        </p>
      </div>
    </ModalBase>
  );
}
