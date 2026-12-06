import type { ReactNode } from "react";

interface ModalBaseProps {
  className?: string;
  onClose: () => void;
  children: ReactNode;
}

export default function ModalBase({ className, onClose, children }: ModalBaseProps) {
  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className={className ? `modal ${className}` : "modal"} onClick={(event) => event.stopPropagation()}>
        {children}
      </div>
    </div>
  );
}
