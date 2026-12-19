import type { RunTableRow } from "../api/mlopsApi";

const METRIC = "metric_";
const BASELINE = "baseline_";
/** The figures that judge a model, the most telling first. */
const JUDGES = ["pr_auc", "auc_roc", "roc_auc", "auc", "f1", "r2", "accuracy", "rmse", "mae", "log_loss"];
const LOWER_IS_BETTER = /(rmse|mae|mse|mape|loss|error)/;

export interface MainMetric {
  /** The column it is read from: `metric_test_pr_auc`. */
  column: string;
  /** `test pr_auc`. */
  label: string;
  /** The trivial baseline's column for the same figure, when the runs log one. */
  baseline: string | null;
  lowerIsBetter: boolean;
}

const number = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);
const rank = (name: string) => {
  const i = JUDGES.indexOf(name);
  return i < 0 ? JUDGES.length : i;
};

/** The one metric to judge these runs by: on the test split, with a baseline if there is one. */
export function mainMetric(columns: readonly string[]): MainMetric | null {
  const names = columns.filter((c) => c.startsWith(METRIC)).map((c) => c.slice(METRIC.length));
  const candidates = names
    .map((name) => ({ name, split: /^(test|val)_/.exec(name)?.[1] ?? "", figure: name.replace(/^(test|val)_/, "") }))
    .filter((c) => rank(c.figure) < JUDGES.length)
    .map((c) => ({ ...c, baseline: names.includes(BASELINE + c.figure) }));
  const order = { test: 0, val: 1, "": 2 } as Record<string, number>;
  candidates.sort(
    (a, b) => Number(b.baseline) - Number(a.baseline) || order[a.split] - order[b.split] || rank(a.figure) - rank(b.figure),
  );
  const best = candidates[0];
  if (!best) return null;
  return {
    column: METRIC + best.name,
    label: best.split ? `${best.split} ${best.figure}` : best.figure,
    baseline: best.baseline ? METRIC + BASELINE + best.figure : null,
    lowerIsBetter: LOWER_IS_BETTER.test(best.figure),
  };
}

export const metricValue = (row: RunTableRow, column: string | null): number | null => (column ? number(row[column]) : null);

/** How much better than its baseline a run is (negative: worse), whichever way the metric points. */
export function gain(row: RunTableRow, metric: MainMetric): number | null {
  const value = metricValue(row, metric.column);
  const base = metricValue(row, metric.baseline);
  if (value == null || base == null) return null;
  return metric.lowerIsBetter ? base - value : value - base;
}

/** The run with the best figure; null when there is nothing to choose: fewer than two runs, or a tie at the top. */
export function bestRun(rows: readonly RunTableRow[], metric: MainMetric): string | null {
  const scored = rows.filter((r) => metricValue(r, metric.column) != null);
  if (scored.length < 2) return null;
  const sign = metric.lowerIsBetter ? 1 : -1;
  const value = (r: RunTableRow) => metricValue(r, metric.column)!;
  const [first, second] = [...scored].sort((a, b) => sign * (value(a) - value(b)));
  return value(first) === value(second) ? null : first.run_id;
}

/** `0.791`, `1 284`, `0.0010`. */
export function formatMetric(value: number | null | undefined): string {
  if (value == null) return "—";
  if (Number.isInteger(value)) return value.toLocaleString("en-US").replace(/,/g, " ");
  return Math.abs(value) >= 100 ? value.toFixed(1) : Math.abs(value) >= 0.01 ? value.toFixed(3) : value.toPrecision(2);
}

/** `+0.790`, `−0.012`. */
export const formatGain = (value: number): string => `${value < 0 ? "−" : "+"}${formatMetric(Math.abs(value))}`;
