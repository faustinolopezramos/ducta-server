import type { ReactNode } from "react";
import { Button } from "../../components/ui/Button";
import { EmptyState } from "../../components/ui/EmptyState";
import { StatusBadge, type Status } from "../../components/ui/StatusBadge";
import { useQualityScore } from "../../api/qualityApi";
import { IconGauge, IconX } from "@tabler/icons-react";
import { Panel } from "../../components/ui/Panel";
import { Skeleton } from "../../components/ui/Skeleton";

// ─────────────────────────────────────────────
// COMPOSITE SCORE (linked from Execution History via ?run_id=)
// ─────────────────────────────────────────────

/** Maps a gate's action (pass/warn/block, ducta/check/gate.py's GateAction) to
 *  a StatusBadge status — "warn" must render distinctly from "pass", not as
 *  a green success (it previously fell through to the 2-way "not block"
 *  branch and rendered identically to a real pass). */
const GATE_ACTION_STATUS: Record<string, Status> = {
  pass: "success",
  warn: "warning",
  block: "failed",
};

function metric(title: string, value: string, help: string) {
  return (
    <div className="quality-stat">
      <dt>{title}</dt>
      <dd>{value}</dd>
      <dd className="quality-stat__help">{help}</dd>
    </div>
  );
}

/** A 0–1 score as a percentage: "100%", "97.3%". */
export function scorePercent(value: number | null | undefined): string {
  if (typeof value !== "number") return "—";
  const pct = value * 100;
  return `${Number.isInteger(pct) ? pct : pct.toFixed(1)}%`;
}

export function ScoreSection({
  runId,
  env,
  pipelineName,
  project,
  onClear,
  title = "Pipeline quality score",
  runLabel,
  picker,
}: {
  runId: string;
  env?: string;
  pipelineName?: string;
  project?: string;
  /** Only for a run someone picked: the latest run's score has nothing to clear. */
  onClear?: () => void;
  title?: string;
  /** The run in words (pipeline · when); the raw id otherwise. */
  runLabel?: string;
  /** Choose another run. */
  picker?: ReactNode;
}) {
  const score = useQualityScore(runId, env, pipelineName, project);

  return (
    <Panel>
      <div className="quality-score-head">
        <h2 className="quality-section-title">
          {title}
          <span className={`quality-score-run${runLabel ? "" : " mono"}`}>{runLabel ?? runId}</span>
        </h2>
        {picker}
        {onClear && (
          <Button variant="ghost" size="sm" onClick={onClear} leftIcon={<IconX size={14} />}>
            Clear
          </Button>
        )}
      </div>

      {score.isLoading && <Skeleton variant="text" width="50%" />}

      {!score.isLoading && (score.isError || score.data === null) && (
        <EmptyState
          icon={IconGauge}
          title="No quality data for this run"
          description="The pipeline ran without quality checks, or its reports were removed."
          size="sm"
        />
      )}

      {score.data && (
        <div>
          <dl className="quality-stats">
            {metric("Health index", scorePercent(score.data.health_index), "Average score of every dataset this run checked.")}
            {metric("Sanity score", scorePercent(score.data.sanity_score), score.data.sanity_score == null ? "Checks on what a node receives: none in this run." : "Checks on what each node receives, before it works.")}
            {metric("Data quality (DQ) score", scorePercent(score.data.dq_score), "Checks on what each node writes: nulls, duplicates, ranges and rules.")}
          </dl>
          {score.data.nodes_blocked?.length > 0 && (
            <div className="quality-score-group">
              <span className="quality-label">Nodes blocked</span>
              <div className="quality-chips">
                {score.data.nodes_blocked.map((n: string) => (
                  <StatusBadge key={n} status="failed" label={n} size="sm" />
                ))}
              </div>
            </div>
          )}
          {score.data.gate_actions && Object.keys(score.data.gate_actions).length > 0 && (
            <div className="quality-score-group">
              <span className="quality-label">Gate actions</span>
              <div className="quality-chips">
                {Object.entries(score.data.gate_actions as Record<string, string>).map(([node, action]) => (
                  <StatusBadge
                    key={node}
                    status={GATE_ACTION_STATUS[action] ?? "idle"}
                    label={`${node}: ${action}`}
                    size="sm"
                  />
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </Panel>
  );
}
