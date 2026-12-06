interface BannerProps {
  message: { kind: "info" | "error" | "ok"; text: string } | null;
  onClose: () => void;
}

export default function Banner({ message, onClose }: BannerProps) {
  if (!message) return null;
  return (
    <div className={`banner ${message.kind}`} onClick={onClose}>
      {message.text}
    </div>
  );
}

export function SessionNote() {
  return (
    <div className="session-note">
      初稿 / 精修稿仅本次运行有效，请及时导出；服务停止后缓存会清空。
    </div>
  );
}

interface SetupBannerProps {
  missing: number;
  onOpen: () => void;
}

export function SetupBanner({ missing, onOpen }: SetupBannerProps) {
  return (
    <div className="setup-banner">
      <span>准备检查：{missing} 项可选工具未就绪（不影响导入和初稿）</span>
      <button onClick={onOpen}>查看准备清单</button>
    </div>
  );
}
