import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { RunModelFacts } from "./RunModelFacts";

const row = (n: number, auc: number) => ({
  run_id: `r${n}`, pipeline: "ml.x", status: "COMPLETED", started_at: `2026-12-0${n}T00:00:00Z`,
  certificate_id: `c${n}`, metric_test_auc: auc, metric_baseline_auc: 0.5, model_name: "risk", model_version: n,
});
vi.mock("../../api/mlopsApi", () => ({
  useMlopsRunTable: () => ({ data: { columns: ["metric_test_auc", "metric_baseline_auc"], rows: [row(1, 0.7), row(2, 0.8)] } }),
}));

const show = (certificateId?: string) =>
  render(<MemoryRouter><RunModelFacts projectId="p" pipeline="ml.x" env="dev" certificateId={certificateId} /></MemoryRouter>);

describe("RunModelFacts", () => {
  it("compares the run with its baseline and with the run before it", () => {
    show("c2");
    const facts = screen.getByRole("region", { name: "Model" });
    expect(facts).toHaveTextContent("0.800 · best run");
    expect(facts).toHaveTextContent("beats it by 0.300");
    expect(facts).toHaveTextContent("+0.100");
    expect(screen.getByRole("link", { name: "risk v2" })).toHaveAttribute("href", "/p/p/models?pipeline=ml.x");
  });
  it("shows nothing for a run that logged no experiment", () => {
    show("other");
    expect(screen.queryByRole("region")).toBeNull();
  });
});
