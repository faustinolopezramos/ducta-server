import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

const calls: { url: string; body?: unknown }[] = [];
const product = {
  id: "p1", dataset: "gold.sales", name: "Sales", metrics: ["Revenue"], dimensions: ["Region"],
  freshness: { latest: { run_id: "r2" }, certified: { run_id: "r1", certified_by: { username: "ana" } }, stale_hours: 2, newer_uncertified: true },
};
const board = {
  id: "d1", name: "Weekly",
  tiles: [{ id: "t1", title: "Revenue", product_id: "p1", plan: {}, data_product: "Sales",
    snapshot: { run_id: "r1", taken_at: "x", answer: { result: { columns: [{ name: "Revenue" }], rows: [[42]] } } },
    warnings: ["A newer run of gold.sales is not certified: showing the last certified one."] }],
};

vi.mock("../../api/client", () => {
  const client = {
    get: (url: string) => {
      if (url === "/auth/me") return Promise.resolve({ data: { id: "u", username: "ana", permissions: ["*"] } });
      if (url.endsWith("/data-products")) return Promise.resolve({ data: [product] });
      if (url.endsWith("/dashboards")) return Promise.resolve({ data: [{ id: "d1", name: "Weekly", tiles: [] }] });
      if (url.endsWith("/dashboards/d1")) return Promise.resolve({ data: board });
      if (url.endsWith("/insights")) return Promise.resolve({ data: { insights: [{ kind: "trend", metric: "Revenue",
        sentence: "Revenue trends up: about 20% from 2026-01 to 2026-06.", evidence: { periods: ["2026-01"], values: [1], sql: "SELECT 1" } }], skipped: {} } });
      return Promise.resolve({ data: {} });
    },
    post: (url: string, body: unknown) => { calls.push({ url, body }); return Promise.resolve({ data: { id: "d2", name: "x", tiles: [] } }); },
  };
  return { default: client, executionClient: client };
});

const { AnalysisPage } = await import("./index");

const renderPage = () =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={["/p/demo/analysis"]}>
        <Routes><Route path="/p/:projectId/analysis" element={<AnalysisPage />} /></Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );

beforeEach(() => { calls.length = 0; });

describe("AnalysisPage", () => {
  it("shows a product's certified run and that a newer one is not certified, with its insights", async () => {
    renderPage();
    expect(await screen.findByText("Certified run r1 by ana")).toBeTruthy();
    expect(screen.getByText("A newer run is not certified yet")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Sales/ }));
    expect(await screen.findByText(/Revenue trends up/)).toBeTruthy();
  });

  it("shows a dashboard's certified tile and refreshes it", async () => {
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: "Weekly" }));
    expect(await screen.findByText("From certified run r1")).toBeTruthy();
    expect(screen.getByText("42")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Refresh from certified runs" }));
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("/dashboards/d1/refresh"))).toBe(true));
  });

  it("publishes a certified dataset as a data product", async () => {
    renderPage();
    const open = await screen.findByRole("button", { name: "Publish a data product" });
    await waitFor(() => expect((open as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(open);
    fireEvent.change(await screen.findByLabelText(/Certified dataset/), { target: { value: "gold.orders" } });
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Orders" } });
    fireEvent.change(screen.getByLabelText(/Approved metrics/), { target: { value: "Orders, Revenue" } });
    fireEvent.click(screen.getByRole("button", { name: "Publish" }));
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("/data-products"))).toBe(true));
    expect(calls.find((c) => c.url.endsWith("/data-products"))!.body).toMatchObject({ dataset: "gold.orders", metrics: ["Orders", "Revenue"] });
  });
});
