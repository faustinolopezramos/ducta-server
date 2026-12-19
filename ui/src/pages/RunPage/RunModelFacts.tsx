import { Link } from "react-router-dom";
import { useMlopsRunTable } from "../../api/mlopsApi";
import { bestRun, formatGain, formatMetric, gain, mainMetric, metricValue } from "../../utils/mlMetrics";
import { routes } from "../../utils/routes";

/** Other figures named beside the main one. */
const MAX_OTHERS = 5;

/**
 * What an ML run produced: its main metric against the baseline and the run before it,
 * and the model it registered. The run page said how long it took and nothing about
 * whether the model was any good.
 */
export function RunModelFacts({
  projectId,
  pipeline,
  env,
  certificateId,
}: {
  projectId: string;
  pipeline: string;
  env: string;
  certificateId?: string | null;
}) {
  const { data: table } = useMlopsRunTable(env, pipeline, projectId);
  const rows = [...(table?.rows ?? [])].sort((a, b) => Date.parse(b.started_at ?? "") - Date.parse(a.started_at ?? ""));
  const at = certificateId ? rows.findIndex((r) => r.certificate_id === certificateId) : -1;
  const row = rows[at];
  const metric = mainMetric(table?.columns ?? []);
  if (!row || !metric) return null;
  const value = metricValue(row, metric.column);
  if (value == null) return null;
  const lift = gain(row, metric);
  const before = rows.slice(at + 1).find((r) => metricValue(r, metric.column) != null);
  const change = before ? value - metricValue(before, metric.column)! : null;
  const better = change == null || Math.abs(change) < 1e-9 ? null : change > 0 !== metric.lowerIsBetter;
  const others = (table?.columns ?? [])
    .filter((c) => c.startsWith("metric_test_") && c !== metric.column && !c.includes("ci95") && metricValue(row, c) != null)
    .slice(0, MAX_OTHERS);

  return (
    <section className="run-page__section" aria-labelledby="run-model">
      <h2 id="run-model" className="run-page__h">Model</h2>
      <dl className="run-page__facts">
        <div>
          <dt>{metric.label}</dt>
          <dd>
            <strong>{formatMetric(value)}</strong>
            {bestRun(rows, metric) === row.run_id && " · best run"}
          </dd>
        </div>
        {lift != null && (
          <div>
            <dt>Baseline</dt>
            <dd>
              {formatMetric(metricValue(row, metric.baseline))}{" "}
              <span className={lift > 0 ? "run-page__good" : "run-page__bad"}>
                ({lift > 0 ? `beats it by ${formatMetric(lift)}` : `does not beat it: ${formatGain(lift)}`})
              </span>
            </dd>
          </div>
        )}
        {change != null && (
          <div>
            <dt>Against the run before</dt>
            <dd className={better == null ? undefined : better ? "run-page__good" : "run-page__bad"}>
              {better == null ? "the same" : formatGain(change)}
            </dd>
          </div>
        )}
        {others.map((c) => (
          <div key={c}>
            <dt>{c.slice("metric_".length).replace(/^test_/, "test ")}</dt>
            <dd>{formatMetric(metricValue(row, c))}</dd>
          </div>
        ))}
        <div>
          <dt>Registered model</dt>
          <dd>
            <Link to={`${routes.section(projectId, "models")}?pipeline=${encodeURIComponent(pipeline)}`}>
              {row.model_name ? `${row.model_name} v${row.model_version ?? "?"}` : "None: see its experiments"}
            </Link>
          </dd>
        </div>
      </dl>
    </section>
  );
}
