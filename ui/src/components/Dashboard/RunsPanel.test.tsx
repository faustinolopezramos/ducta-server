import { describe, expect, it } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { RunsPanel } from "./RunsPanel";
import type { RunLike } from "../../utils/dashboardStats";

const now = new Date().toISOString();
const run = (over: Partial<RunLike>): RunLike => ({ id: "r1", pipeline_name: "orders.stream", project_id: "p", status: "running", started_at: now, ...over });

function show(props: Partial<React.ComponentProps<typeof RunsPanel>>) {
  return render(
    <MemoryRouter>
      <RunsPanel active={[]} attention={[]} projectName={(id) => id ?? null} {...props} />
    </MemoryRouter>,
  );
}

describe("RunsPanel", () => {
  it("does not list a healthy running stream as needing attention", () => {
    show({ active: [run({})] });
    expect(screen.queryByRole("region", { name: "Needs attention" })).toBeNull();
    expect(within(screen.getByRole("region", { name: "Running now" })).getByText("orders.stream")).toBeInTheDocument();
  });

  it("keeps failures apart from what runs", () => {
    const failed = run({ id: "r2", pipeline_name: "gold.x", status: "failed" });
    show({ active: [run({})], attention: [{ run: failed, failures: 1 }] });
    expect(within(screen.getByRole("region", { name: "Needs attention" })).getByText("gold.x")).toBeInTheDocument();
  });

  it("explains failures a later run fixed instead of denying them", () => {
    show({ failedLast24h: 2 });
    expect(screen.getByRole("status")).toHaveTextContent("the 2 failures of the last 24 h were fixed by a later run");
    expect(screen.queryByText(/Nothing failed/)).toBeNull();
  });
});
