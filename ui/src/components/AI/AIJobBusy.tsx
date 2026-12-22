import type { ReactNode } from "react";
import { Button } from "../ui/Button";

/** An AI job at work: what it is doing, for how long, and a way to stop it. */
export function AIJobBusy({
  label,
  elapsed,
  isLocal,
  localNote = "local models can take a minute",
  onStop,
  stopping,
}: {
  label: ReactNode;
  elapsed?: string | null;
  isLocal?: boolean;
  localNote?: string;
  /** Absent until the job has an id. */
  onStop?: () => void;
  stopping?: boolean;
}) {
  return (
    <div className="ai-explanation__busy">
      <span className="ai-step-num ai-step-num--running" aria-hidden="true" />
      <span>
        {label}
        {elapsed ? ` · ${elapsed}` : "…"}
        {isLocal ? <span className="ai-dim"> ({localNote})</span> : null}
      </span>
      {onStop && (
        <Button type="button" variant="ghost" size="sm" loading={stopping} onClick={onStop}>
          Stop
        </Button>
      )}
    </div>
  );
}
