import type { ComponentType, ReactNode } from "react";
import "../../pages/AIPage/ai.css";

/** One thing to start, as a row: what it is, what it does, and its button. */
export function ActionRow({
  icon: Icon,
  title,
  children,
  action,
}: {
  icon: ComponentType<any>;
  title: string;
  children: ReactNode;
  action: ReactNode;
}) {
  return (
    <li className="ai-action">
      <span className="ai-action__icon" aria-hidden="true">
        <Icon size={20} stroke={1.6} />
      </span>
      <div className="ai-action__body">
        <h3>{title}</h3>
        <p>{children}</p>
      </div>
      <div className="ai-action__cta">{action}</div>
    </li>
  );
}
