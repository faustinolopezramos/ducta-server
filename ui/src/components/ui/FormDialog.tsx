import { useRef, type ReactNode } from "react";
import { useDialogA11y } from "../../hooks/useDialogA11y";
import { Overlay } from "./Overlay";

/** The small form dialogs of a pipeline: add a node, run with options, make a template. */
export function FormDialog({
  label,
  className = "",
  onClose,
  children,
}: {
  label: string;
  className?: string;
  onClose: () => void;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDivElement>(null);
  useDialogA11y(ref, onClose);
  return (
    <Overlay className="add-node-overlay" onClose={onClose}>
      <div
        ref={ref}
        className={`add-node-form ${className}`.trim()}
        role="dialog"
        aria-modal="true"
        aria-label={label}
        tabIndex={-1}
      >
        {children}
      </div>
    </Overlay>
  );
}
