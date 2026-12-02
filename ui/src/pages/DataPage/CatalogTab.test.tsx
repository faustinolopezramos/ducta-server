import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

let datasets: unknown[] = [];

vi.mock("../../api/queries/datasets", () => ({
  useProjectDatasets: () => ({ data: { project_id: "demo", datasets, count: datasets.length }, isLoading: false, isError: false }),
}));
vi.mock("../../api/understandApi", () => ({
  useUnderstandDatasets: () => ({
    data: [{ name: "source.creditcard_csv", profile: { rows: 284807, created_at: new Date().toISOString() } }],
  }),
}));

const { CatalogTab } = await import("./CatalogTab");

const renderTab = () =>
  render(
    <MemoryRouter>
      <CatalogTab projectId="demo" />
    </MemoryRouter>,
  );

describe("CatalogTab", () => {
  it("lists every declared dataset with who writes it, who reads it and its profile", () => {
    datasets = [
      {
        name: "source.creditcard_csv",
        layer: null,
        format: "csv",
        declared_in: ["catalog.yaml"],
        producers: [],
        consumers: [{ node: "bronze.land_transactions", pipeline: "bronze.ingestion" }],
      },
      {
        name: "bronze.fraud.transactions",
        layer: "bronze",
        format: "parquet",
        declared_in: ["catalog.yaml"],
        producers: [{ node: "bronze.land_transactions", pipeline: "bronze.ingestion" }],
        consumers: [],
      },
    ];
    renderTab();
    const table = screen.getByRole("table");
    const source = within(table).getByRole("link", { name: "source.creditcard_csv" });
    expect(source.getAttribute("href")).toBe("/p/demo/datasets/source.creditcard_csv");
    expect(within(table).getByText(/284,807 rows/)).toBeTruthy();
    expect(within(table).getByText("Not profiled")).toBeTruthy();
    expect(within(table).getAllByText("bronze.ingestion").length).toBe(2);
    expect(screen.getByText("2 datasets")).toBeTruthy();
  });

  it("points to Sources when the catalog is empty", () => {
    datasets = [];
    renderTab();
    expect(screen.getByText("No datasets in the catalog yet")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Add a source" }).getAttribute("href")).toBe("/p/demo/data/sources");
  });
});
