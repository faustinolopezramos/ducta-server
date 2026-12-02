import React, { useState } from "react";
import { StatusBadge, type Status } from "../ui/StatusBadge";
import { IconChevronDown, IconChevronRight } from "@tabler/icons-react";
import "./report.styles.css";

// Shared quality-report types and result renderers, used by both the
// Quality page and the Run-checks modal.

export interface CheckResultRow {
  check_name: string;
  passed: boolean;
  severity?: "ERROR" | "WARNING" | string;
  message?: string;
  details?: Record<string, unknown>;
}

export interface QualityReportSource {
  input_path?: string;
  format?: string;
  config_path?: string | null;
  checks?: Record<string, unknown> | null;
  fail_fast?: boolean;
}

export interface QualityReportData {
  dataset_name?: string;
  passed?: boolean;
  score?: number;
  run_id?: string;
  created_at?: string;
  elapsed_seconds?: number;
  results?: CheckResultRow[];
  status?: string;
  message?: string;
  source?: QualityReportSource;
}

export function checkStatus(row: CheckResultRow): Status {
  if (row.passed) return "success";
  return row.severity === "WARNING" ? "warning" : "failed";
}

/** Collapsible raw JSON, kept for debugging without cluttering the main view. */
export function RawJson({ data }: { data: unknown }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="report__s1">
      <button
        onClick={() => setOpen((o) => !o)}
        className="report__s2"
      >
        {open ? <IconChevronDown size={12} /> : <IconChevronRight size={12} />}
        Raw JSON
      </button>
      {open && (
        <pre
          className="report__s3"
        >
          {JSON.stringify(data, null, 2)}
        </pre>
      )}
    </div>
  );
}

/** One check result row, with an optional disclosure for its `details`. */
function CheckResultRowView({ r }: { r: CheckResultRow }) {
  const [open, setOpen] = useState(false);
  const detailEntries = r.details ? Object.entries(r.details) : [];

  return (
    <li className="check-row">
      <StatusBadge status={checkStatus(r)} size="sm" variant={checkStatus(r) === "success" ? "dot" : "subtle"} />
      <div className="check-row__body">
        <div className="check-row__name">{r.check_name}</div>
        {r.message && <div className="check-row__message">{r.message}</div>}
        {detailEntries.length > 0 && (
          <div className="check-row__details">
            <button type="button" className="check-row__toggle" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
              {open ? <IconChevronDown size={12} aria-hidden="true" /> : <IconChevronRight size={12} aria-hidden="true" />}
              {open ? "Hide" : "Show"} details ({detailEntries.length})
            </button>
            {open && (
              <dl className="check-row__grid">
                {detailEntries.map(([k, v]) => (
                  <React.Fragment key={k}>
                    <dt>{k}</dt>
                    <dd>{typeof v === "object" ? JSON.stringify(v) : String(v)}</dd>
                  </React.Fragment>
                ))}
              </dl>
            )}
          </div>
        )}
      </div>
    </li>
  );
}

/** Structured per-check result list. */
export function CheckResultsList({ results }: { results: CheckResultRow[] }) {
  return (
    <ul className="check-list">
      {results.map((r) => (
        <CheckResultRowView key={r.check_name} r={r} />
      ))}
    </ul>
  );
}
