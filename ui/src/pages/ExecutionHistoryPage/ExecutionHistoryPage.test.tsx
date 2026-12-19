import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

const bulkCancel = vi.fn();
const rows = [
  { id: "run-a", pipeline_name: "silver.clean", status: "running", project_id: "demo", started_at: "2026-12-01T00:00:00Z" },
  { id: "run-b", pipeline_name: "silver.clean", status: "success", project_id: "demo", started_at: "2026-12-01T00:00:00Z" },
];

vi.mock("../../api/queries", () => ({
  useExecutionList: () => ({ data: { executions: rows, total: 2 }, isLoading: false, error: null }),
}));
vi.mock("../../api/mutations", () => ({ useBulkCancelExecutions: () => ({ mutate: bulkCancel, isPending: false }) }));
vi.mock("../../hooks/useProjects", () => ({
  useProjectList: () => ({ projects: [] }),
  useProjectName: () => (id: string) => id,
}));
vi.mock("./QueueIndicator", () => ({ QueueIndicator: () => null }));
vi.mock("./FilterBar", () => ({ FilterBar: () => null }));
vi.mock("./executionColumns", () => ({
  executionColumns: () => [{ key: "id", header: "Run", cell: (r: { id: string }) => r.id }],
  isActiveExecution: (r: { status: string }) => r.status === "running",
  computeSweepStats: () => ({}),
  ExecutionRowDetail: () => null,
}));

const { ExecutionHistoryPage } = await import("./index");

function Where() {
  return <span data-testid="where">{useLocation().pathname}</span>;
}

const renderPage = () =>
  render(
    <MemoryRouter initialEntries={["/p/demo/runs"]}>
      <Routes>
        <Route path="*" element={<><ExecutionHistoryPage projectId="demo" /><Where /></>} />
      </Routes>
    </MemoryRouter>,
  );

beforeEach(() => bulkCancel.mockReset());

describe("ExecutionHistoryPage", () => {
  it("asks before cancelling the selected runs, and cancels only the active ones", () => {
    renderPage();
    fireEvent.click(screen.getByRole("checkbox", { name: "Select row run-a" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Select row run-b" }));
    fireEvent.click(screen.getByRole("button", { name: /Cancel selected/ }));
    expect(bulkCancel).not.toHaveBeenCalled();
    expect(screen.getByRole("dialog", { name: "Cancel 1 run?" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Cancel runs" }));
    expect(bulkCancel.mock.calls[0][0]).toEqual(["run-a"]);
  });

  it("opens a run's own page from its row", () => {
    renderPage();
    fireEvent.click(screen.getByText("run-b"));
    expect(screen.getByTestId("where").textContent).toBe("/p/demo/runs/run-b");
  });
});
