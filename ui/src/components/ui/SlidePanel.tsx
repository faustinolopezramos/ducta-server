import { useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { ICONS } from "../icons";
import { useDialogA11y } from "../../hooks/useDialogA11y";
import "./SlidePanel.styles.css";

interface SlidePanelProps {
  title?: ReactNode;
  /** Extra controls rendered in the header, left of the close button. */
  headerActions?: ReactNode;
  onClose: () => void;
  /** CSS width (clamped to viewport). Default 600px. */
  width?: number | string;
  /** Render a dimming overlay behind the panel. Default false (non-blocking). */
  overlay?: boolean;
  children: ReactNode;
}

/**
 * Right-side slide-in drawer with accessible dialog semantics: Esc-to-close,
 * focus trap, restore focus on unmount, role="dialog" + aria-modal. Replaces the
 * ad-hoc `position: fixed` drawers that duplicated this logic per page.
 */
export function SlidePanel({
  title,
  headerActions,
  onClose,
  width = 600,
  overlay = false,
  children,
}: SlidePanelProps) {
  const panelRef = useRef<HTMLDivElement>(null);
  useDialogA11y(panelRef, onClose);

  const widthValue = typeof width === "number" ? `min(${width}px, 90vw)` : width;

  const panel = (
    <div
      ref={panelRef}
      role="dialog"
      aria-modal="true"
      aria-label={typeof title === "string" ? title : "Panel"}
      tabIndex={-1}
      className="slide-panel__s6 slide-panel__panel" style={{ width: widthValue }}
    >
      <div
        className="slide-panel__s5"
        >
        <div className="slide-panel__s1">{title}</div>
        <div className="slide-panel__s2">
          {headerActions}
          <button
            onClick={onClose}
            aria-label="Close panel"
            className="slide-panel__s3"
          >
            {ICONS.CLOSE}
          </button>
        </div>
      </div>
      <div className="slide-panel__s4">
        {children}
      </div>
    </div>
  );

  if (!overlay) return panel;

  // In the body, as `Overlay` is: the scrim must cover the rail and header too.
  return createPortal(
    <>
      {/* Scrim: click-to-dismiss is a convenience next to Escape (bound by
          `useDialogA11y`) and the panel's own close control. */}
      <div
        role="presentation"
        data-dialog-overlay=""
        onClick={onClose}
        className="slide-panel__s7 slide-panel__scrim"
      />
      {panel}
    </>,
    document.body,
  );
}
