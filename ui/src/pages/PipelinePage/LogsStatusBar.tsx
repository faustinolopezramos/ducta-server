import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { IconChevronUp, IconChevronDown, IconTerminal2 } from "@tabler/icons-react";
import { useLogsStore, useLogLevelCounts } from "../../store/logsStore";
import { statusLabel } from "../../components/ui/statusMeta";
import { formatRelative } from "../../utils/timeLabels";
import type { RunProgress } from "../../utils/runProgress";

/** The pipeline's latest recorded run, for when nothing ran in this session. */
export interface LastRunSummary {
  status: string;
  started_at?: string | null;
  finished_at?: string | null;
}

// Persistent 26px strip under the canvas: the last execution's outcome is
// always visible; clicking it expands the logs layer over the canvas.
export function LogsStatusBar({
  execStatus,
  progress,
  open,
  onToggle,
  diagnoseHref,
  lastRun,
}: {
  execStatus: string | null;
  /** How far the run is, over this pipeline's own nodes (`runProgress`). */
  progress: RunProgress;
  open: boolean;
  onToggle: () => void;
  /** The failed run's page — why it failed and what changed. */
  diagnoseHref?: string;
  lastRun?: LastRunSummary | null;
}) {
  const levelCounts = useLogLevelCounts();
  const totalLogs = useLogsStore((s) => s.currentLogs.length);
  const { done: doneNodes, failed: failedNodes, live, total: nodeCount, upstream } = progress;
  const isRunning = execStatus === "running" || execStatus === "pending";
  const errors = levelCounts.ERROR ?? 0;
  const warnings = levelCounts.WARNING ?? 0;

  let stateClass = "idle";
  // Numbers stay in mono (they're measurements, like elapsed time elsewhere in
  // the log viewer); the surrounding words are sans — this bar used to be
  // mono end-to-end, which read "Logs"/"Running" as data instead of chrome.
  let summary: ReactNode = totalLogs > 0
    ? <><span className="sb-mono">{totalLogs}</span> entries</>
    : lastRun
      ? <>Last run {statusLabel(lastRun.status).toLowerCase()} · {formatRelative(lastRun.finished_at ?? lastRun.started_at)}</>
      : "No runs yet";
  if (isRunning) {
    stateClass = "running";
    summary = upstream
      ? <>Running upstream · <span className="sb-mono">{upstream.step}/{upstream.steps}</span> {upstream.pipeline}</>
      : <>Running · <span className="sb-mono">{doneNodes}/{nodeCount}</span> nodes{live > 0 && <> · {live} streaming</>}</>;
  } else if (failedNodes > 0 || execStatus === "failed" || execStatus === "error") {
    stateClass = "failed";
    summary = failedNodes > 0
      ? <>Failed · <span className="sb-mono">{failedNodes}</span> node{failedNodes !== 1 ? "s" : ""}</>
      : "Failed";
  } else if (execStatus === "completed" || execStatus === "success") {
    stateClass = "success";
    summary = <>{statusLabel("success")} · <span className="sb-mono">{doneNodes}/{nodeCount}</span> nodes</>;
  }

  const bar = (
    <button
      className={`pipeline-status-bar sb-${stateClass}`}
      onClick={onToggle}
      aria-expanded={open}
    >
      <IconTerminal2 size={12} stroke={1.75} aria-hidden="true" />
      <span>Logs</span>
      <span className="sb-dot" />
      <span className="sb-summary">{summary}</span>
      {errors > 0 && <span className="sb-badge sb-badge-error">{errors} err</span>}
      {warnings > 0 && <span className="sb-badge sb-badge-warn">{warnings} warn</span>}
      <span className="sb-spacer" />
      {open ? <IconChevronDown size={13} /> : <IconChevronUp size={13} />}
    </button>
  );
  if (!diagnoseHref) return bar;
  return (
    <div className="pipeline-status-row">
      {bar}
      <Link className="pipeline-status-diagnose" to={diagnoseHref}>Diagnose →</Link>
    </div>
  );
}
