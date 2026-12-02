import type { ComponentType, ReactNode } from "react";
import "./EmptyState.css";

interface EmptyStateProps {
  /** Tabler icon component (e.g. IconInbox). Typed loosely to match forwardRef icons. */

  icon?: ComponentType<any>;
  title: string;
  /** One or two sentences; may carry inline markup such as a copyable command. */
  description?: ReactNode;
  /** Optional call-to-action(s) rendered below the description. */
  action?: ReactNode;
  /** Vertical padding; "sm" for inline panels, "lg" for full-page. */
  size?: "sm" | "lg";
}

/**
 * Consistent empty-state placeholder: centered icon + title + description + CTA.
 * Every empty state says what to do next — an action, a link or a command.
 */
export function EmptyState({ icon: Icon, title, description, action, size = "lg" }: EmptyStateProps) {
  return (
    <div className={`empty-state empty-state--${size}`}>
      {Icon && (
        <span className="empty-state__icon" aria-hidden>
          <Icon size={size === "lg" ? 36 : 28} stroke={1.25} />
        </span>
      )}
      <div className="empty-state__title">{title}</div>
      {description && <div className="empty-state__description">{description}</div>}
      {action && <div className="empty-state__action">{action}</div>}
    </div>
  );
}
