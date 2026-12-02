import type React from "react";
import { useState, useEffect } from "react";
import { IconChevronUp } from "@tabler/icons-react";
import { StatusBadge } from "../ui";
import { formatDuration } from "../../utils/formatDuration";
import "./ExecutionStatus.styles.css";

// ─────────────────────────────────────────────
// EXECUTION STATUS — compact inline indicator.
// Status pill (icon + label + color via StatusBadge),
// live elapsed / final duration, and an expandable
// error snippet when the run failed.
// ─────────────────────────────────────────────

/** Returns elapsed seconds since `startedAt` (live-counting). Only ticks when started. */
function useElapsed(startedAt: string | null | undefined) {
  const origin = startedAt ? new Date(startedAt).getTime() : null;
  // The clock is state; the elapsed count is derived from it. Storing the
  // count instead meant the effect had to seed it with a synchronous setState
  // on mount and reset it to 0 on every change of `startedAt`.
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    if (origin === null) return;
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, [origin]);

  return origin === null ? 0 : Math.max(0, Math.floor((now - origin) / 1000));
}

/**
 * ExecutionStatus
 *
 * Props:
 *   execution  ExecutionResponse | null — from useExecutionStatus()
 *   compact    boolean — show the status pill as a dot only (no label text)
 */
export function ExecutionStatus({
  execution,
  compact = false,
}: {
  execution: any;
  compact?: boolean;
}) {
  const [expandedError, setExpandedError] = useState(false);
  const isRunning = execution?.status === "running";
  const elapsed = useElapsed(isRunning ? execution?.started_at : null);

  if (!execution) return null;

  const { status, duration_seconds, error_message } = execution;

  // Expanded error view
  if (expandedError && error_message) {
    return (
      <div
        className="execution-status__s1"
        >
        <div
          className="execution-status__s2"
          >
          <StatusBadge status={status} size="sm" />
          <button
            onClick={() => setExpandedError(false)}
            className="execution-status__s3"
            aria-label="Contraer error"
            title="Collapse error"
          >
            <IconChevronUp size={14} />
          </button>
        </div>
        <pre
          className="execution-status__s4"
          >
          {error_message}
        </pre>
      </div>
    );
  }

  return (
    <div className="execution-status__s5">
      <StatusBadge status={status} size="sm" variant={compact ? "dot" : "subtle"} />

      {/* Timer while running */}
      {status === "running" && execution.started_at && <span className="execution-status__s7">{formatDuration(elapsed)}</span>}

      {/* Final duration */}
      {(status === "success" || status === "failed") && duration_seconds != null && (
        <span className="execution-status__s7">{formatDuration(Math.round(duration_seconds))}</span>
      )}

      {/* Error snippet (click to expand) */}
      {status === "failed" && error_message && (
        <button
          onClick={() => setExpandedError(true)}
          className="execution-status__s6"
          title={`Click to expand full error\n\n${error_message}`}
          aria-label="Expandir mensaje de error completo"
        >
          {error_message} ▼
        </button>
      )}
    </div>
  );
}
