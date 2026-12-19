import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { nodeNamesOf, UseInPipelineDialog } from "./UseInPipelineDialog";

const calls = vi.hoisted(() => ({ create: vi.fn(), ops: vi.fn(), fn: vi.fn(), mode: "engineering" }));
vi.mock("../../hooks/useWorkMode", () => ({ useWorkMode: () => ({ mode: calls.mode, canEngineer: true }) }));
vi.mock("../../api/mutations", () => ({
  useCreatePipeline: () => ({ mutateAsync: calls.create }),
  apiErrorMessage: (e: unknown, fallback?: string) => (e instanceof Error ? e.message : fallback ?? ""),
}));
vi.mock("../../api/mutations/pipelineOps", () => ({ usePipelineOps: () => ({ mutateAsync: calls.ops }) }));
vi.mock("../Pipeline/functionStub", () => ({ useCreateFunction: () => ({ mutateAsync: calls.fn }) }));
vi.mock("../../api/queries/projectPipelines", () => ({
  useServerProjectPipelines: () => ({ data: { pipelines: { "silver.sales": { nodes: [{ name: "silver.clean_orders" }] } } } }),
}));
vi.mock("../../api/queries/datasets", () => ({
  useProjectDatasets: () => ({ data: { datasets: [{ name: "sources.orders" }] } }),
}));

const renderDialog = (datasets = ["sources.orders"]) =>
  render(
    <MemoryRouter initialEntries={["/p/demo/sources"]}>
      <Routes>
        <Route path="/p/demo/sources" element={<UseInPipelineDialog projectId="demo" datasets={datasets} onClose={() => {}} />} />
        <Route path="/p/demo/pipelines/:pipeline" element={<p>pipeline page</p>} />
      </Routes>
    </MemoryRouter>,
  );

beforeEach(() => {
  calls.create.mockReset().mockResolvedValue({});
  calls.ops.mockReset().mockResolvedValue({ version: "v", inverse: [] });
  calls.fn.mockReset().mockResolvedValue({ created: true });
  calls.mode = "engineering";
});

describe("nodeNamesOf", () => {
  it("reads node names however the spec lists them", () => {
    expect(nodeNamesOf({ a: { nodes: ["x"] }, b: { nodes: [{ name: "y" }] }, c: { nodes: { z: {} } } })).toEqual(["x", "y", "z"]);
  });
});

describe("UseInPipelineDialog", () => {
  it("creates a pipeline with a node that reads the data, writes a cleaned copy and runs a new function", async () => {
    renderDialog();
    expect((screen.getByLabelText("Pipeline name") as HTMLInputElement).value).toBe("silver.orders");
    expect((screen.getByLabelText("Writes") as HTMLInputElement).value).toBe("silver.orders.orders_clean");
    // A node name is unique in the project.
    expect(screen.getByLabelText("Node name")).toHaveAttribute("aria-invalid", "true");
    fireEvent.change(screen.getByLabelText("Node name"), { target: { value: "silver.tidy_orders" } });
    fireEvent.click(screen.getByRole("button", { name: "Create pipeline and node" }));

    expect(await screen.findByText("pipeline page")).toBeInTheDocument();
    expect(calls.create).toHaveBeenCalledWith({ projectId: "demo", name: "silver.orders", spec: { nodes: [], type: "batch", requires_dates: false } });
    expect(calls.ops).toHaveBeenCalledWith({
      projectId: "demo",
      pipeline: "silver.orders",
      ops: [{ op: "add_node", node: "silver.tidy_orders", run: "src.silver:clean_orders", inputs: { orders: "sources.orders" }, outputs: ["silver.orders.orders_clean"] }],
      newDatasets: { "silver.orders.orders_clean": {} },
    });
    expect(calls.fn).toHaveBeenCalledWith({ run: "src.silver:clean_orders", params: ["orders"] });
  });

  it("adds the node to an existing pipeline, and shows a refusal in the dialog", async () => {
    calls.ops.mockRejectedValueOnce(new Error("The change would leave the project invalid: catalog.yaml:3 — nope"));
    renderDialog();
    fireEvent.click(screen.getByRole("button", { name: /Existing pipeline/ }));
    fireEvent.change(screen.getByLabelText("Add it to"), { target: { value: "silver.sales" } });
    fireEvent.change(screen.getByLabelText("Node name"), { target: { value: "silver.tidy_orders" } });
    fireEvent.click(screen.getByRole("button", { name: "Add node" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/^nope$/);
    expect(calls.create).not.toHaveBeenCalled();
    expect(calls.fn).not.toHaveBeenCalled();
  });

  it("asks a builder for no function: it is named after the data", async () => {
    calls.mode = "builder";
    renderDialog();
    expect(screen.queryByLabelText("Runs")).toBeNull();
    fireEvent.change(screen.getByLabelText("Node name"), { target: { value: "silver.tidy_orders" } });
    fireEvent.click(screen.getByRole("button", { name: "Create pipeline and node" }));
    await waitFor(() => expect(calls.fn).toHaveBeenCalledWith({ run: "src.silver:clean_orders", params: ["orders"] }));
  });
});
