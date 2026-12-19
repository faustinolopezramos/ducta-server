import { describe, expect, it } from "vitest";
import { bestRun, formatGain, gain, mainMetric } from "./mlMetrics";
import type { RunTableRow } from "../api/mlopsApi";

const row = (run_id: string, extra: Record<string, unknown>): RunTableRow => ({ run_id, pipeline: "ml.x", status: "COMPLETED", ...extra });

describe("mlMetrics", () => {
  it("judges by the test figure that has a baseline", () => {
    const m = mainMetric(["metric_baseline_pr_auc", "metric_fraud_cases_test", "metric_val_pr_auc", "metric_test_pr_auc", "metric_test_roc_auc"])!;
    expect(m).toEqual({ column: "metric_test_pr_auc", label: "test pr_auc", baseline: "metric_baseline_pr_auc", lowerIsBetter: false });
    expect(mainMetric(["run_id", "metric_fraud_cases"])).toBeNull();
  });
  it("knows that a smaller error is better", () => {
    const m = mainMetric(["metric_baseline_rmse", "metric_test_rmse"])!;
    const rows = [row("a", { metric_baseline_rmse: 10, metric_test_rmse: 4 }), row("b", { metric_baseline_rmse: 10, metric_test_rmse: 12 })];
    expect(gain(rows[0], m)).toBe(6);
    expect(formatGain(gain(rows[1], m)!)).toBe("−2");
    expect(bestRun(rows, m)).toBe("a");
  });
  it("names no best run when there is only one", () => {
    expect(bestRun([row("a", { metric_test_auc: 0.9 })], mainMetric(["metric_test_auc"])!)).toBeNull();
    // A tie has no best.
    expect(bestRun([row("a", { metric_test_auc: 0.9 }), row("b", { metric_test_auc: 0.9 })], mainMetric(["metric_test_auc"])!)).toBeNull();
  });
});
