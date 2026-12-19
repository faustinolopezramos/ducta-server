import type { ReactNode } from "react";
import { createPortal } from "react-dom";

const MARK = "data-dialog-overlay";

/**
 * The backdrop of a blocking dialog, over the whole window. It renders in
 * `document.body`: under `.page-transition`, whose transform contains fixed
 * descendants, it would cover the page but leave the rail and header clickable —
 * one click there left the page and lost what was typed.
 */
export function Overlay({
  className,
  onClose,
  children,
}: {
  className: string;
  /** A click on the backdrop. Escape and the dialog's own controls close it too. */
  onClose: () => void;
  children: ReactNode;
}) {
  return createPortal(
    <div
      className={className}
      role="presentation"
      {...{ [MARK]: "" }}
      onClick={(e) => e.target === e.currentTarget && onClose()}
    >
      {children}
    </div>,
    document.body,
  );
}

/** Whether a blocking dialog covers the window: what is under it must not act. */
export const hasBlockingDialog = () => document.querySelector(`[${MARK}]`) !== null;
