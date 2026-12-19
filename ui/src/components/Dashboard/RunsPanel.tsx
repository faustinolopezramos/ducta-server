import { Link } from "react-router-dom";
import { IconCircleCheck } from "@tabler/icons-react";
import { isStuckQueued, type AttentionItem, type RunLike } from "../../utils/dashboardStats";
import { formatRelative, formatUtc } from "../../utils/timeLabels";
import type { PipelineSchedule } from "../../api/schedulesApi";
import { statusMetaFor } from "../ui/statusMeta";
import { routes } from "../../utils/routes";

/** Rows shown before the rest are left to the History page. */
const MAX_ROWS = 6;

interface RunsPanelProps {
  active: RunLike[];
  attention: AttentionItem[];
  /** Display name for a project id, falling back to the id itself. */
  projectName: (id: string | null | undefined) => string | null;
  loading?: boolean;
  /** Cancels a group of runs stuck in the queue; without it the group has no button. */
  onCancelStuck?: (ids: string[]) => void;
  /** The next scheduled run, named in the all-clear line (the stat row is hidden then). */
  next?: PipelineSchedule | null;
  /** Failures of the last 24 hours, those a later run already fixed included. */
  failedLast24h?: number;
}

interface Row {
  key: string;
  run: RunLike;
  meta: string;
  to: string;
  status: string;
  /** Runs this row stands for when it groups a pipeline's stuck queue. */
  stuckIds?: string[];
}

/**
 * What needs a look (failures, runs stuck in the queue), then what is simply
 * running, each under its own small label: a healthy live stream listed as needing
 * attention taught people to ignore the list. When nothing needs a
 * look, one quiet line says so rather than leaving the section blank, which on
 * first load reads as unfinished rather than as good news.
 */
export function RunsPanel({ active, attention, projectName, loading = false, onCancelStuck, next = null, failedLast24h = 0 }: RunsPanelProps) {
  if (loading) return null;

  const historyLink = (run: RunLike) =>
    run.origin === "cli" && run.project_id
      ? routes.runOrCertificate(run.project_id, run)
      : `/workspace/executions?run=${encodeURIComponent(run.id)}`;

  // Stuck runs of one pipeline read as one problem, not as N identical rows.
  const stuckGroups = new Map<string, RunLike[]>();
  for (const run of active) {
    if (!isStuckQueued(run)) continue;
    const key = `${run.project_id ?? ""}/${run.pipeline_name}`;
    stuckGroups.set(key, [...(stuckGroups.get(key) ?? []), run]);
  }

  const problems: Row[] = [
    ...attention.map((item) => ({
      key: item.run.id,
      run: item.run,
      to: historyLink(item.run),
      status: item.run.status,
      meta: [
        (statusMetaFor(item.run.status)?.label ?? "Failed").toLowerCase(),
        formatRelative(item.run.started_at ?? item.run.finished_at),
        item.failures > 1 ? `${item.failures}× in 24h` : null,
      ]
        .filter(Boolean)
        .join(" · "),
    })),
    ...[...stuckGroups].map(([key, runs]) => {
      const oldest = runs[runs.length - 1];
      const first = runs[0];
      return {
        key: `stuck:${key}`,
        run: first,
        to: first.project_id ? routes.runs(first.project_id, { pipeline: first.pipeline_name }) : historyLink(first),
        status: "stuck",
        meta: `${runs.length > 1 ? `${runs.length} runs ` : ""}stuck in queue · since ${formatRelative(oldest.started_at ?? oldest.finished_at)}`,
        stuckIds: runs.map((r) => r.id),
      };
    }),
  ];
  const running: Row[] = active
      .filter((run) => !isStuckQueued(run))
      .map((run) => {
        const since = formatRelative(run.started_at ?? run.finished_at);
        return {
          key: run.id,
          run,
          to: historyLink(run),
          status: run.status,
          meta: run.status === "pending" ? `queued · ${since}` : `running · started ${since}`,
        };
      });

  // Nothing to look at: one line, with no section label above it. The stat row
  // is hidden in this case too, so the next run is named here.
  if (problems.length === 0 && running.length === 0) {
    return (
      <p className="dash-all-clear" role="status">
        <IconCircleCheck size={15} stroke={1.8} aria-hidden="true" />
        <span>
          {failedLast24h > 0
            ? `Nothing needs attention: the ${failedLast24h === 1 ? "failure" : `${failedLast24h} failures`} of the last 24 h ${failedLast24h === 1 ? "was" : "were"} fixed by a later run.`
            : "Nothing failed or running right now."}{" "}
          <span className="dash-all-clear__next">
            Next run:{" "}
            {next ? (
              <span title={formatUtc(next.next_run_at)}>
                {next.pipeline_name}, {formatRelative(next.next_run_at)}
              </span>
            ) : (
              <Link to="/workspace/schedules">none scheduled</Link>
            )}
          </span>
        </span>
      </p>
    );
  }

  return (
    <>
      {problems.length > 0 && (
        <RunRows id="dash-attention-title" title="Needs attention" rows={problems} projectName={projectName} onCancelStuck={onCancelStuck} />
      )}
      {running.length > 0 && (
        <RunRows id="dash-running-title" title="Running now" rows={running} projectName={projectName} onCancelStuck={onCancelStuck} />
      )}
    </>
  );
}

function RunRows({
  id,
  title,
  rows,
  projectName,
  onCancelStuck,
}: { id: string; title: string; rows: Row[] } & Pick<RunsPanelProps, "projectName" | "onCancelStuck">) {
  const shown = rows.slice(0, MAX_ROWS);
  const overflow = rows.length - shown.length;
  return (
    <section className="dash-attention-section" aria-labelledby={id}>
      <h2 id={id} className="dash-section-title">
        {title}
      </h2>

      <ul className="dash-attention">
          {shown.map(({ key, run, meta, to, status, stuckIds }) => (
            <li key={key} className="dash-attention-item">
              <Link to={to} className="dash-attention-row" data-status={status}>
                <span className="dash-dot" aria-hidden="true" />
                <span className="dash-attention-name">
                  {projectName(run.project_id) && (
                    <span className="dash-attention-project">{projectName(run.project_id)} / </span>
                  )}
                  {run.pipeline_name}
                </span>
                <span className="dash-attention-meta">{meta}</span>
              </Link>
              {stuckIds && onCancelStuck && (
                <button type="button" className="dash-attention-action" onClick={() => onCancelStuck(stuckIds)}>
                  {stuckIds.length > 1 ? "Cancel all" : "Cancel"}
                </button>
              )}
            </li>
          ))}
          {overflow > 0 && (
            <li className="dash-attention-more">
              <Link to="/workspace/executions">{overflow} more in History →</Link>
            </li>
          )}
        </ul>
    </section>
  );
}
