import { statusLabel } from "../../components/ui/statusMeta";
import { colors } from "../../theme/tokens";
import "./PipelineHealthStrip.styles.css";

/** A quiet "how has this pipeline been doing lately" signal, shown only when
 *  a single pipeline is filtered — one tick per terminal run, oldest to
 *  newest, colored the same way status already is everywhere else. It's
 *  explicitly scoped to "last N loaded runs", not all-time health: there's
 *  no aggregation endpoint for the latter, and overclaiming would be worse
 *  than not showing it. */
export function PipelineHealthStrip({
  pipelineName,
  executions,
}: Readonly<{ pipelineName: string; executions: { status: string }[] }>) {
  const terminal = executions.filter((e) => e.status === "success" || e.status === "failed");
  if (terminal.length === 0) return null;

  const successCount = terminal.filter((e) => e.status === "success").length;
  const ticks = [...terminal].reverse(); // executions arrive newest-first; show oldest→newest

  return (
    <div
      className="pipeline-health-strip__s1"
      >
      <span>
        {pipelineName}: {successCount}/{terminal.length} succeeded (last {terminal.length} runs)
      </span>
      <div className="pipeline-health-strip__s2" aria-hidden="true">
        {ticks.map((e, i) => (
          <span
            key={i}
            title={statusLabel(e.status)}
            className="pipeline-health-strip__s3" style={{ background: e.status === "success" ? colors.success : colors.danger, opacity: e.status === "success" ? 0.7 : 1 }}
          />
        ))}
      </div>
    </div>
  );
}
