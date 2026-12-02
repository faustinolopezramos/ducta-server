/**
 * Structured result of the deep preflight — the UI counterpart of
 * `ducta config validate`. Shows every configuration error/warning up front so
 * the user fixes them before running, instead of digging through run logs.
 */
import { IconCircleCheck, IconAlertTriangle, IconX } from "@tabler/icons-react";
import type { PreflightResult } from "../../api/certificatesApi";
import "./PreflightPanel.styles.css";

export function PreflightPanel({
  result,
  onClose,
}: {
  result: PreflightResult;
  onClose: () => void;
}) {
  const ok = result.ok && result.warnings.length === 0;
  return (
    <div
      role="status"
      aria-label={`Resultado del preflight de ${result.pipeline}`}
      className="preflight-panel__s5" style={{ border: `1px solid ${result.ok ? "var(--border)" : "var(--danger)"}` }}
    >
      <div className="preflight-panel__s6" style={{ marginBottom: ok ? 0 : 8 }}>
        {result.ok ? (
          <IconCircleCheck size={16} className="u-text-success" />
        ) : (
          <IconAlertTriangle size={16} className="u-text-danger" />
        )}
        <strong className="preflight-panel__s1">
          Preflight {result.ok ? "passed" : `found ${result.errors.length} error(s)`} —{" "}
          {result.pipeline}
        </strong>
        <button
          onClick={onClose}
          aria-label="Cerrar resultado de preflight"
          className="preflight-panel__s2"
        >
          <IconX size={14} />
        </button>
      </div>
      {result.errors.map((err, i) => (
        <div key={`e${i}`} className="preflight-panel__s3">
          ✗ {err}
        </div>
      ))}
      {result.warnings.map((warn, i) => (
        <div key={`w${i}`} className="preflight-panel__s4">
          ⚠ {warn}
        </div>
      ))}
    </div>
  );
}
