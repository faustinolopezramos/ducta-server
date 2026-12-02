import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Source, Upload } from "../../api/sourcesApi";

const now = new Date().toISOString();
const ready: Source = {
  id: "s1",
  name: "Ventas 2026",
  slug: "ventas_2026",
  kind: "file",
  description: "Monthly sales by store",
  owner: "ana",
  status: "ready",
  config: { filename: "ventas_2026.xlsx", format: "xlsx", options: { sheet: "Ventas" } },
  has_credentials: false,
  details: {
    datasets: ["sources.ventas_2026"],
    rows: 12478,
    skipped_rows: 2,
    columns: [
      { name: "store", type: "VARCHAR", kind: "text", label: "Text" },
      { name: "total", type: "DOUBLE", kind: "decimal", label: "Decimal" },
    ],
    imported_at: now,
  },
  created_at: now,
  updated_at: now,
};
const failed: Source = {
  ...ready,
  id: "s2",
  name: "Clientes",
  slug: "clientes",
  status: "failed",
  details: { last_error: "3 row(s) could not be read (line 41: Expected Number of Columns: 4 Found: 5)." },
};
const db: Source = {
  ...ready,
  id: "s3",
  name: "Tienda",
  slug: "tienda",
  kind: "sqlite",
  status: "connected",
  config: { kind: "sqlite", path: "shop.db" },
  details: {},
};
const upload: Upload = {
  upload_id: "u".repeat(32),
  filename: "clientes.csv",
  kind: "csv",
  size: 2048,
  preview: {
    kind: "csv",
    detected: { encoding: "utf-8", delimiter: ";", header: true, decimal: "," },
    options: { encoding: "utf-8", delimiter: ";", header: true, decimal: "," },
    columns: [
      { name: "id", type: "BIGINT", kind: "integer", label: "Whole number" },
      { name: "amount", type: "DOUBLE", kind: "decimal", label: "Decimal" },
    ],
    rows: [{ id: 1, amount: 10.5 }],
    total_rows: 2,
    invalid_rows: 1,
    errors: [{ line: 4, message: "Expected Number of Columns: 2 Found: 3" }],
  },
};

let sources: Source[] = [];
let permissions: string[] = ["*"];
const posts: { url: string; body: unknown; params?: unknown }[] = [];

vi.mock("../../api/client", () => {
  const client = {
    get: (url: string) => {
      if (url === "/auth/me") return Promise.resolve({ data: { id: "u", username: "u", permissions } });
      if (url.endsWith("/sources")) return Promise.resolve({ data: sources });
      if (url.includes("/uploads/") && url.endsWith("/preview")) return Promise.resolve({ data: upload });
      if (url.endsWith("/schemas")) return Promise.resolve({ data: ["main"] });
      if (url.endsWith("/tables")) return Promise.resolve({ data: [{ name: "orders", kind: "table" }] });
      if (url.endsWith("/tables/preview"))
        return Promise.resolve({
          data: { schema: "main", table: "orders", columns: upload.preview.columns, rows: [{ id: 1, amount: 2.5 }], total_rows: 30 },
        });
      if (url.endsWith("/tables/describe"))
        return Promise.resolve({
          data: {
            schema: "main", table: "orders", columns: upload.preview.columns, comment: null, primary_key: ["id"],
            foreign_keys: [{ columns: ["customer_id"], references: { schema: "main", table: "customers", columns: ["id"] } }],
          },
        });
      if (url.endsWith("/sources/engine"))
        return Promise.resolve({
          data: {
            recommended: "pandas", current: "spark", chosen_explicitly: false, has_pipelines: false,
            reasons: ["every dataset is a local file and the data (1.0 MB) fits in memory: no Java or Spark needed"],
            data_bytes: 1048576, threshold_bytes: 1073741824, ready: { pandas: true, spark: false },
          },
        });
      const match = sources.find((s) => url.endsWith(`/sources/${s.id}`));
      if (match) return Promise.resolve({ data: match });
      return Promise.resolve({ data: {} });
    },
    put: (url: string, body: unknown) => {
      posts.push({ url, body });
      return Promise.resolve({
        data: {
          recommended: "pandas", current: "pandas", chosen_explicitly: true, has_pipelines: false, reasons: [],
          data_bytes: 1, threshold_bytes: 2, ready: { pandas: true, spark: false },
        },
      });
    },
    post: (url: string, body: unknown, config?: { params?: unknown }) => {
      posts.push({ url, body, params: config?.params });
      if (url.endsWith("/sources/uploads")) return Promise.resolve({ data: upload });
      if (url.endsWith("/import") && url.includes("/uploads/"))
        return Promise.resolve({ data: { ...ready, id: "s9", name: "Clientes", status: "importing" } });
      if (url.endsWith("/databases/test")) return Promise.resolve({ data: { ok: true, server_version: "3.45" } });
      if (url.endsWith("/databases")) return Promise.resolve({ data: db });
      if (url.endsWith(`/${db.id}/import`)) return Promise.resolve({ data: { ...db, status: "importing" } });
      if (url.endsWith("/tables/explore"))
        return Promise.resolve({
          data: {
            schema: "main", table: "orders", on_sample: true, cached: false,
            sample: { rows: 30, requested_rows: 10000, stopped_by: null, taken_at: "2026-11-30T09:00:00Z" },
            declared: { primary_key: ["id"], foreign_keys: [] },
            profile: { row_count: 30, columns: [{ name: "id", kind: "numeric", null_rate: 0, distinct_count: 30, is_key_candidate: true }] },
          },
        });
      return Promise.resolve({ data: {} });
    },
    delete: () => Promise.resolve({ data: {} }),
  };
  return { default: client, executionClient: client };
});

const { SourcesPage } = await import("./index");

const renderAt = (path = "/p/demo/sources") =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/p/:projectId/sources" element={<SourcesPage />} />
          <Route path="/p/:projectId/datasets/:dataset" element={<p>dataset page</p>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );

beforeEach(() => {
  sources = [ready, failed, db];
  permissions = ["*"];
  posts.length = 0;
});

describe("SourcesPage", () => {
  it("lists the sources with their status and counts", async () => {
    renderAt();
    const table = await screen.findByRole("region", { name: "Sources" });
    expect(await within(table).findByText("Ventas 2026")).toBeTruthy();
    expect(within(table).getByText("Ready")).toBeTruthy();
    expect(within(table).getByText("Needs attention")).toBeTruthy();
    expect(within(table).getByText("Connected")).toBeTruthy();
    expect(within(table).getByText("12,478")).toBeTruthy();
    expect(within(table).getByText(/line 41/)).toBeTruthy();
  });

  it("advises the engine the data calls for and switches on request", async () => {
    renderAt();
    expect(await screen.findByText("This project runs on Spark.")).toBeTruthy();
    expect(screen.getByText(/no Java or Spark needed/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Run on pandas" }));
    await waitFor(() => expect(posts.some((p) => p.url.endsWith("/sources/engine"))).toBe(true));
    expect(posts.find((p) => p.url.endsWith("/sources/engine"))!.body).toEqual({ engine: "pandas" });
    expect(await screen.findByText("This project runs on pandas (no Java needed).")).toBeTruthy();
  });

  it("says how to start when there is nothing yet", async () => {
    sources = [];
    renderAt();
    expect(await screen.findByText("No files or databases added here yet")).toBeTruthy();
    expect(screen.getByRole("link", { name: "See the catalog" }).getAttribute("href")).toMatch(/\/data\/catalog$/);
  });

  it("shows one source: rows, columns in words and a link to its dataset", async () => {
    renderAt("/p/demo/sources?source=s1");
    expect(await screen.findByRole("heading", { name: "Ventas 2026" })).toBeTruthy();
    expect(screen.getByText("12,478")).toBeTruthy();
    expect(screen.getByText("sources.ventas_2026")).toBeTruthy();
    expect(screen.getByText("Decimal", { exact: false })).toBeTruthy();
    fireEvent.click(screen.getByRole("link", { name: "Explore data" }));
    expect(await screen.findByText("dataset page")).toBeTruthy();
  });

  it("says why a source failed", async () => {
    renderAt("/p/demo/sources?source=s2");
    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText("Clientes could not be imported")).toBeTruthy();
    expect(within(alert).getByText(/line 41/)).toBeTruthy();
  });

  it("uploads a file, shows what it holds and its bad rows, then imports it", async () => {
    renderAt();
    const add = await screen.findByRole("button", { name: "Add source" });
    await waitFor(() => expect((add as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(add);
    const file = new File(["id;amount\n1;10,5\n"], "clientes.csv", { type: "text/csv" });
    fireEvent.change(screen.getByLabelText("Choose file"), { target: { files: [file] } });

    expect(await screen.findByRole("heading", { name: "clientes.csv" })).toBeTruthy();
    expect(posts[0].url).toBe("/projects/demo/sources/uploads");
    expect(posts[0].params).toEqual({ filename: "clientes.csv" });
    expect(screen.getByText("1 row could not be read")).toBeTruthy();
    expect(screen.getByText(/Line 4: Expected Number of Columns/)).toBeTruthy();
    expect(screen.getByText("Whole number", { exact: false })).toBeTruthy();

    const button = screen.getByRole("button", { name: "Import 2 rows" });
    fireEvent.click(screen.getByLabelText(/Import without the 1 row/));
    expect((button as HTMLButtonElement).disabled).toBe(true); // bad rows, not skipped
    fireEvent.click(screen.getByLabelText(/Import without the 1 row/));
    fireEvent.click(button);
    await waitFor(() => expect(posts.some((p) => p.url.endsWith(`/uploads/${upload.upload_id}/import`))).toBe(true));
    const sent = posts.find((p) => p.url.endsWith("/import"))!.body as Record<string, unknown>;
    expect(sent).toMatchObject({ name: "Clientes", skip_invalid_rows: true, options: { delimiter: ";", decimal: "," } });
  });

  it("connects a database: test, save, pick a table, import", async () => {
    renderAt("/p/demo/sources?add=database");
    fireEvent.click(await screen.findByLabelText("SQLite"));
    fireEvent.change(screen.getByLabelText("File (inside the workspace)"), { target: { value: "shop.db" } });
    fireEvent.change(screen.getByLabelText(/^Name/), { target: { value: "Tienda" } });
    const save = screen.getByRole("button", { name: "Save and choose tables" });
    expect((save as HTMLButtonElement).disabled).toBe(true); // not tested yet
    fireEvent.click(screen.getByRole("button", { name: "Test connection" }));
    expect(await screen.findByText(/Connected · version 3.45 · read-only/)).toBeTruthy();
    fireEvent.click(save);
    expect(await screen.findByText("orders")).toBeTruthy();
    fireEvent.click(screen.getByLabelText("orders"));
    expect(await screen.findByText("orders · first rows")).toBeTruthy();
    // What the database declares, and a sample explored before importing.
    expect(await screen.findByText("Primary key: id")).toBeTruthy();
    expect(screen.getByText("customer_id → customers (id)")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Explore a sample" }));
    expect(await screen.findByText(/30 rows read \(the whole table\)/)).toBeTruthy();
    expect(screen.getByText(/could identify a row/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Import 1 table" }));
    await waitFor(() => expect(posts.some((p) => p.url.endsWith("/s3/import"))).toBe(true));
    expect(posts.find((p) => p.url.endsWith("/s3/import"))!.body).toEqual({ tables: [{ schema: "main", table: "orders" }] });
  });

  it("lets a viewer look but not add", async () => {
    permissions = ["source.read"];
    renderAt();
    const add = await screen.findByRole("button", { name: "Add source" });
    await waitFor(() => expect((add as HTMLButtonElement).disabled).toBe(true));
  });
});
