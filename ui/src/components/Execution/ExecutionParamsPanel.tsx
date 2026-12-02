import type React from "react";
import { Field } from "../ui";
import "./ExecutionParamsPanel.styles.css";

export function ExecutionParamsPanel({
  startDate,
  endDate,
  onStartDateChange,
  onEndDateChange,
  onClearDates,
  modelVersion,
  onModelVersionChange,
  hyperparams,
  onHyperparamsChange,
  hyperparamsError,
  sweepMode,
  onSweepModeChange,
}: {
  startDate: string;
  endDate: string;
  onStartDateChange: (date: string) => void;
  onEndDateChange: (date: string) => void;
  onClearDates: () => void;
  modelVersion: string;
  onModelVersionChange: (v: string) => void;
  hyperparams: string;
  onHyperparamsChange: (v: string) => void;
  hyperparamsError: string | null;
  sweepMode: boolean;
  onSweepModeChange: (v: boolean) => void;
}) {
  return (
    <div
      role="group"
      aria-label="Run parameters"
      className="execution-params-panel__s1"
    >
      <p
        className="execution-params-panel__s2"
        >
        Execution parameters
      </p>

      <Field label="Start date">
        <input type="date" value={startDate} onChange={(e) => onStartDateChange(e.target.value)} className="execution-params-panel__s6" />
      </Field>

      <Field label="End date">
        <input type="date" value={endDate} onChange={(e) => onEndDateChange(e.target.value)} className="execution-params-panel__s6" />
      </Field>

      {(startDate || endDate) && (
        <button
          onClick={onClearDates}
          className="execution-params-panel__s3"
        >
          Clear dates
        </button>
      )}

      <Field label="Model version">
        <input
          type="text"
          value={modelVersion}
          onChange={(e) => onModelVersionChange(e.target.value)}
          placeholder="e.g. v3 (optional)"
          className="execution-params-panel__s6"
        />
      </Field>

      <Field label={sweepMode ? "Sweep spec (JSON)" : "Hyperparameters (JSON)"}>
        <textarea
          value={hyperparams}
          onChange={(e) => onHyperparamsChange(e.target.value)}
          placeholder={sweepMode ? '{ "lr": [0.01, 0.1], "depth": [3, 5] }' : '{ "lr": 0.01 }'}
          rows={4}
          className="execution-params-panel__s7"
        />
      </Field>
      {hyperparamsError && (
        <span className="execution-params-panel__s4">{hyperparamsError}</span>
      )}

      <label
        className="execution-params-panel__s5"
        >
        <input type="checkbox" checked={sweepMode} onChange={(e) => onSweepModeChange(e.target.checked)} />
        Sweep mode (run one execution per hyperparameter combination)
      </label>
    </div>
  );
}
