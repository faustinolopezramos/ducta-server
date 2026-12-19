import { statusTone } from "../ui/StatusBadge";
import { statusLabel } from "../ui/statusMeta";
import React from "react";
import { SlidePanel } from "../ui/SlidePanel";
import { Link } from "react-router-dom";
import { lastMetricValues, type ExperimentRun, type RunTableRow } from "../../api/mlopsApi";
import { CertificateState } from "../../pages/MLOpsPage/RunBits";
import { routes } from "../../utils/routes";
import "./RunDetailPanel.styles.css";

function kvTable(entries: [string, unknown][]) {
  if (entries.length === 0) {
    return <p className="run-detail-panel__s1">None recorded.</p>;
  }
  return (
    <table className="run-detail-panel__s2">
      <tbody>
        {entries.map(([k, v]) => (
          <tr key={k} className="run-detail-panel__s15">
            <td
              className="run-detail-panel__s3"
              >
              {k}
            </td>
            <td
              className="run-detail-panel__s4"
              >
              {typeof v === "number" ? v : String(v ?? "—")}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

const short = (hash?: string | null) =>
  hash ? hash.replace(/^sha256:/, "").slice(0, 12) : "—";

/** What lets someone trust and trace the run: its certificate, the model it produced, and
 *  the hashes of the code and data it ran on. From the run table (`GET /mlops/run-table`). */
function Evidence({ row, project }: { row: RunTableRow; project?: string }) {
  const entries: [string, React.ReactNode][] = [
    [
      "certificate",
      row.certificate_id ? (
        <span className="run-detail-panel__s5">
          <CertificateState id={row.certificate_id} ok={row.certificate_ok} />
          <Link to={routes.certificate(project || ".", row.certificate_id)}>
            {row.certificate_id.slice(0, 8)}
          </Link>
        </span>
      ) : (
        <CertificateState id={null} />
      ),
    ],
    [
      "model",
      row.model_name
        ? `${row.model_name} v${row.model_version}${row.model_stage ? ` (${row.model_stage})` : ""}`
        : "none registered",
    ],
    ["code hash", short(row.code_hash)],
    ["data hash", short(row.data_hash)],
    [
      "split applied",
      row.split_applied == null ? "—" : row.split_applied ? "yes" : "no: the data was not split",
    ],
    ["git commit", row.git_commit && row.git_commit !== "unknown" ? String(row.git_commit).slice(0, 10) : "—"],
  ];
  return (
    <table
      className="mlops-evidence run-detail-panel__s2"

      >
      <tbody>
        {entries.map(([k, v]) => (
          <tr key={k} className="run-detail-panel__s15">
            <td className="run-detail-panel__s6">{k}</td>
            <td className="run-detail-panel__s7">{v}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** Read-only drill-down for a single experiment run: evidence, final metrics, params, tags. */
export function RunDetailPanel({
  run,
  onClose,
  evidence,
  project,
}: {
  run: ExperimentRun;
  onClose: () => void;
  /** This run's row of the run table, when known: adds the Evidence block. */
  evidence?: RunTableRow;
  project?: string;
}) {
  const metrics = lastMetricValues(run);
  const tone = statusTone(run.status);
  const statusColor = tone === "ok" ? "var(--success)" : tone === "bad" ? "var(--danger)" : "var(--warning)";

  return (
    <SlidePanel
      onClose={onClose}
      width={440}
      title={
        <span className="run-detail-panel__s8">
          Run · {run.name ?? run.run_id.slice(0, 8)}
        </span>
      }
    >
      <div className="run-detail-panel__s9">
        <div className="run-detail-panel__s10">
          <span className="run-detail-panel__s16" style={{ color: statusColor }}>{statusLabel(run.status)}</span>
          {run.duration_seconds != null && (
            <span className="run-detail-panel__s11">
              {Number(run.duration_seconds).toFixed(1)}s
            </span>
          )}
          <span className="run-detail-panel__s12">
            {run.run_id}
          </span>
        </div>

        {evidence && (
          <>
            <span className="run-detail-panel__s17">Evidence</span>
            <Evidence row={evidence} project={project} />
          </>
        )}

        <span className="run-detail-panel__s17">Metrics (final values)</span>
        {kvTable(
          Object.entries(metrics).map(([k, v]) => [k, Number(v).toFixed(6).replace(/\.?0+$/, "")])
        )}

        <span className="run-detail-panel__s17">Hyperparameters</span>
        {kvTable(Object.entries(run.parameters ?? {}))}

        {run.internal_parameters && Object.keys(run.internal_parameters).length > 0 && (
          <details className="mlops-evidence-raw">
            <summary>Recorded by Ducta ({Object.keys(run.internal_parameters).length})</summary>
            {kvTable(Object.entries(run.internal_parameters))}
          </details>
        )}

        <span className="run-detail-panel__s17">Tags</span>
        {kvTable(Object.entries(run.tags ?? {}))}

        {run.artifacts && run.artifacts.length > 0 && (
          <>
            <span className="run-detail-panel__s17">Artifacts</span>
            <ul className="run-detail-panel__s13">
              {run.artifacts.map((a) => (
                <li key={a} className="run-detail-panel__s14">
                  {a}
                </li>
              ))}
            </ul>
          </>
        )}
      </div>
    </SlidePanel>
  );
}
