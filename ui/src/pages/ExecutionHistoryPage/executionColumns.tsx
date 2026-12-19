import { Link, useNavigate } from "react-router-dom";
import { formatDuration as formatUptime } from "../../utils/formatDuration";
import { pipelineType } from "../../utils/pipelineType";
import { routes } from "../../utils/routes";
import { IconAlertTriangle, IconGauge, IconPlayerStop, IconRefresh, IconShieldCheck } from "@tabler/icons-react";
import { StatusBadge } from "../../components/ui/StatusBadge";
import { PipelineTypeTag } from "../../components/ui/PipelineTypeTag";
import type { DataTableColumn } from "../../components/ui/DataTable";
import { useCancelExecution, useRetryExecution } from "../../api/mutations";
import { formatDuration } from "./helpers";
import { formatDate } from "../../utils/formatDate";
import { isStuckQueued } from "../../utils/dashboardStats";
import "./executionTable.css";
import "./executionColumns.styles.css";

export interface ExecutionListItem {
  id: string;
  status: string;
  /** `cli`: started with `ducta start`, known only from its certificate. */
  origin?: "server" | "cli" | "chain";
  /** For a `chain` run: the server run that ran it first. */
  parent_execution_id?: string | null;
  pipeline_name: string;
  node_name?: string;
  project_id?: string;
  env: string;
  started_at?: string;
  finished_at?: string;
  duration_seconds?: number;
  exit_code?: number;
  error_message?: string;
  model_version?: string;
  dry_run?: boolean;
  sweep_id?: string;
  sweep_index?: number;
  certificate_run_id?: string;
}

export function isActiveExecution(execution: ExecutionListItem): boolean {
  return execution.status === "running" || execution.status === "pending";
}

export interface SweepStats {
  total: number;
  success: number;
  failed: number;
  running: number;
}

/** Aggregates per sweep_id, computed once over the currently-loaded rows —
 *  what powers the sweep summary in `ExecutionRowDetail` and the badge
 *  count next to each member's "sweep #N" tag. */
export function computeSweepStats(executions: ExecutionListItem[]): Map<string, SweepStats> {
  const stats = new Map<string, SweepStats>();
  for (const ex of executions) {
    if (!ex.sweep_id) continue;
    const s = stats.get(ex.sweep_id) ?? { total: 0, success: 0, failed: 0, running: 0 };
    s.total += 1;
    if (ex.status === "success") s.success += 1;
    else if (ex.status === "failed") s.failed += 1;
    else if (isActiveExecution(ex)) s.running += 1;
    stats.set(ex.sweep_id, s);
  }
  return stats;
}

/**
 * Per-row actions.
 *
 * Its own component because it owns mutation hooks, which a column's `cell`
 * function cannot call.
 */
function ExecutionActions({
  execution,
  onShowCertificate,
  onToggleDetail,
  detailOpen,
}: Readonly<{
  execution: ExecutionListItem;
  onShowCertificate: (projectId: string, runId: string) => void;
  onToggleDetail: (id: string) => void;
  detailOpen: boolean;
}>) {
  const navigate = useNavigate();
  const { mutate: cancel, isPending: isCancelling } = useCancelExecution();
  const { mutate: retry, isPending: isRetrying } = useRetryExecution();

  const cli = execution.origin === "cli" || execution.origin === "chain";
  const active = !cli && isActiveExecution(execution);
  // A CLI run is not the server's to retry: it has no request to repeat.
  const retryable = !cli && ["failed", "cancelled", "skipped"].includes(execution.status);
  const shortId = execution.id.slice(0, 8);

  return (
    // The row itself navigates; these buttons must not also trigger that.
    <div className="exec-actions" role="presentation" onClick={(e) => e.stopPropagation()}>
      {execution.status === "failed" && execution.error_message && (
        <button
          className="exec-action exec-action--danger"
          title={detailOpen ? "Hide error" : "Preview error without opening the full log"}
          aria-label={detailOpen ? `Hide error for run ${shortId}` : `Preview error for run ${shortId}`}
          aria-expanded={detailOpen}
          onClick={() => onToggleDetail(execution.id)}
        >
          <IconAlertTriangle size={15} stroke={1.75} aria-hidden="true" />
        </button>
      )}
      {active && (
        <button
          className="exec-action exec-action--danger"
          title="Cancel run"
          aria-label={`Cancel run ${shortId}`}
          onClick={() => cancel(execution.id)}
          disabled={isCancelling}
        >
          <IconPlayerStop size={15} stroke={1.75} aria-hidden="true" />
        </button>
      )}
      {retryable && (
        <button
          className="exec-action"
          title="Retry run"
          aria-label={`Retry run ${shortId}`}
          onClick={() => retry(execution.id)}
          disabled={isRetrying}
        >
          <IconRefresh size={15} stroke={1.75} aria-hidden="true" />
        </button>
      )}
      {!active && !execution.dry_run && (
        <button
          className="exec-action"
          title="Pipeline quality score for this run"
          aria-label={`Quality score for run ${shortId}`}
          onClick={() =>
            navigate(
              `/workspace/quality?run_id=${encodeURIComponent(
                execution.certificate_run_id ?? execution.id
              )}&env=${encodeURIComponent(execution.env)}&pipeline_name=${encodeURIComponent(
                execution.pipeline_name
              )}&project=${encodeURIComponent(execution.project_id ?? "")}`
            )
          }
        >
          <IconGauge size={15} stroke={1.75} aria-hidden="true" />
        </button>
      )}
      {execution.certificate_run_id && execution.project_id && (
        <button
          className="exec-action exec-action--accent"
          title="View Run Certificate (tamper-evident proof of this run)"
          aria-label={`View run certificate for run ${shortId}`}
          onClick={() => onShowCertificate(execution.project_id!, execution.certificate_run_id!)}
        >
          <IconShieldCheck size={15} stroke={1.75} aria-hidden="true" />
        </button>
      )}
    </div>
  );
}

export function executionColumns(
  onShowCertificate: (projectId: string, runId: string) => void,
  onToggleDetail: (id: string) => void,
  expandedId: string | null,
  sweepStats: Map<string, SweepStats>,
  {
    showProject = true,
    projectName = (id) => id ?? "—",
    typeOf = () => undefined,
  }: {
    showProject?: boolean;
    projectName?: (id: string | null | undefined) => string;
    /** A run's pipeline type; undefined when the pipeline is gone. */
    typeOf?: (ex: ExecutionListItem) => string | undefined;
  } = {},
): DataTableColumn<ExecutionListItem>[] {
  const columns: DataTableColumn<ExecutionListItem>[] = [
    {
      key: "status",
      header: "Status",
      sortable: true,
      cell: (ex) => (
        <span className="exec-status-cell">
          {/* Success is the common case: a dot and a word. Anything else keeps its badge. */}
          <StatusBadge status={ex.status} size="sm" variant={ex.status === "success" ? "dot" : "subtle"} />
          {isStuckQueued(ex) && (
            <span className="exec-stuck" title="Queued for more than 10 minutes: its worker may be gone. Cancel it and run again.">
              stuck
            </span>
          )}
          {ex.origin === "cli" && (
            <span className="exec-origin" title="Started with ducta start: known from its Run Certificate, without server logs">
              CLI
            </span>
          )}
          {ex.origin === "chain" && ex.parent_execution_id && ex.project_id && (
            <Link
              className="exec-origin"
              to={routes.run(ex.project_id, ex.parent_execution_id)}
              title="Ran first, as an upstream of another run. Open that run."
              onClick={(e) => e.stopPropagation()}
            >
              via {ex.parent_execution_id.slice(0, 8)}
            </Link>
          )}
        </span>
      ),
    },
    {
      key: "pipeline_name",
      header: "Pipeline",
      sortable: true,
      cell: (ex) => {
        const stats = ex.sweep_id ? sweepStats.get(ex.sweep_id) : undefined;
        return (
          <span className="exec-pipeline">
            <span>{ex.pipeline_name}</span>
            {ex.node_name && <span className="exec-node">[{ex.node_name}]</span>}
            {ex.sweep_id && (
              <button
                className="exec-sweep"
                title={`Sweep ${ex.sweep_id}${stats ? ` — ${stats.total} runs` : ""}`}
                onClick={(e) => {
                  e.stopPropagation();
                  onToggleDetail(ex.id);
                }}
              >
                sweep{ex.sweep_index != null ? ` #${ex.sweep_index}` : ""}
                {stats && stats.total > 1 ? ` · ${stats.total}` : ""}
              </button>
            )}
          </span>
        );
      },
    },
    {
      key: "type",
      header: "Type",
      cell: (ex) => (typeOf(ex) ? <PipelineTypeTag type={typeOf(ex)} /> : "—"),
    },
    {
      key: "project_id",
      header: "Project",
      sortable: true,
      mono: true,
      cell: (ex) => projectName(ex.project_id),
    },
    {
      key: "env",
      header: "Env",
      sortable: true,
      mono: true,
      cell: (ex) => (
        <>
          {ex.env}
          {ex.dry_run && <span className="exec-dry">dry</span>}
        </>
      ),
    },
    {
      key: "started_at",
      header: "Started",
      sortable: true,
      cell: (ex) => formatDate(ex.started_at),
    },
    {
      key: "duration_seconds",
      header: "Duration",
      sortable: true,
      align: "right",
      mono: true,
      cell: (ex) => {
        // A live stream has no duration yet: how long it has been up, and its monitor.
        const streams = ["streaming", "hybrid"].includes(pipelineType(typeOf(ex)));
        if (!streams || ex.status !== "running" || !ex.started_at) return formatDuration(ex.duration_seconds);
        const up = formatUptime(Math.max(0, (Date.now() - Date.parse(ex.started_at)) / 1000), "uptime");
        return ex.project_id ? (
          <Link to={routes.stream(ex.project_id, ex.id)} title="Open the live monitor" onClick={(e) => e.stopPropagation()}>
            up {up}
          </Link>
        ) : `up ${up}`;
      },
    },
    {
      key: "id",
      header: "ID",
      mono: true,
      cell: (ex) => ex.id.slice(0, 8),
    },
    {
      key: "actions",
      header: "",
      headerLabel: "Run actions",
      align: "right",
      cell: (ex) => (
        <ExecutionActions
          execution={ex}
          onShowCertificate={onShowCertificate}
          onToggleDetail={onToggleDetail}
          detailOpen={expandedId === ex.id}
        />
      ),
    },
  ];
  // Under a project every row is that project's: the column only repeats it.
  return showProject ? columns : columns.filter((c) => c.key !== "project_id");
}

/** The row detail shown by DataTable's `renderRowDetail`: a quick error
 *  snippet in place (no need to open the full log drawer just to see what
 *  went wrong) and/or, for a sweep member, the sweep's aggregate outcome —
 *  context that's otherwise invisible when every run in a sweep shows up as
 *  an unrelated-looking row. */
export function ExecutionRowDetail({
  execution,
  sweepStats,
}: Readonly<{ execution: ExecutionListItem; sweepStats: Map<string, SweepStats> }>) {
  const stats = execution.sweep_id ? sweepStats.get(execution.sweep_id) : undefined;
  return (
    <div
      role="presentation"
      onClick={(e) => e.stopPropagation()}
      className="execution-columns__s1"
    >
      {stats && (
        <div className="execution-columns__s2">
          Sweep {execution.sweep_id} · {stats.total} runs:{" "}
          <span className="execution-columns__s3">{stats.success} success</span>,{" "}
          <span className="execution-columns__s4">{stats.failed} failed</span>
          {stats.running > 0 && (
            <>
              , <span className="execution-columns__s5">{stats.running} running</span>
            </>
          )}
        </div>
      )}
      {execution.error_message && (
        <div className="execution-columns__s6">{execution.error_message}</div>
      )}
    </div>
  );
}
