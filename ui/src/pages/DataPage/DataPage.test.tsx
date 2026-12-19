import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Definition, Relationship, StoredProfile, UnderstandDataset } from "../../api/understandApi";

const now = new Date().toISOString();
const datasets: UnderstandDataset[] = [
  { name: "sources.pedidos", description: "", format: "parquet", readable: true, reason: null,
    profile: { id: "p1", created_at: now, rows: 18532, columns: 3, anomalies: 2, current: true } },
  { name: "sources.clientes", description: "", format: "parquet", readable: true, reason: null, profile: null },
  { name: "gold.big", description: "", format: "delta", readable: false, reason: "a Delta table: profiling it needs Spark", profile: null },
];
const profile: StoredProfile = {
  id: "p1", dataset: "sources.pedidos", env: "dev", created_by: "ana", created_at: now,
  profile: {
    dataset_name: "sources.pedidos", row_count: 18532, column_count: 3, duplicate_rows: 12, sampled: false, sample_rows: null,
    gaps: [], format: "parquet", profiled_at: now,
    columns: [
      { name: "pedido_id", dtype: "int64", kind: "numeric", null_count: 0, null_rate: 0, distinct_count: 18532, is_key_candidate: true,
        minimum: 1, maximum: 18532, mean: 9000, top_values: {}, histogram: [], min_text: null, max_text: null, min_length: null, max_length: null, looks_like: null, anomalies: [] },
      { name: "importe", dtype: "float64", kind: "numeric", null_count: 0, null_rate: 0, distinct_count: 4812, is_key_candidate: false,
        minimum: 0.5, maximum: 98400, mean: 120, top_values: {}, histogram: [{ lower: 0, upper: 10, count: 100 }, { lower: 10, upper: 20, count: 3 }],
        min_text: null, max_text: null, min_length: null, max_length: null, looks_like: null,
        anomalies: [{ kind: "outliers", detail: "3 value(s) outside [-10, 1200]", count: 3 }] },
      { name: "canal", dtype: "object", kind: "categorical", null_count: 0, null_rate: 0, distinct_count: 1, is_key_candidate: false,
        minimum: null, maximum: null, mean: null, top_values: { web: 18532 }, histogram: [], min_text: null, max_text: null, min_length: 3, max_length: 3, looks_like: null,
        anomalies: [{ kind: "constant", detail: "every value is the same" }] },
    ],
  },
};
const rel: Relationship = {
  id: "r1", from_dataset: "sources.pedidos", from_column: "cliente_id", to_dataset: "sources.clientes", to_column: "id",
  cardinality: "many_to_one", status: "suggested", origin: "discovery", confidence: 0.94,
  evidence: ["99.2% of the 84 distinct values of cliente_id exist in sources.clientes.id"],
  model: null, decided_by: null, decided_at: null, created_at: now,
};
const rev = (over: Partial<Definition["current"] & object> = {}) => ({
  number: 1, body: { aggregation: "sum", dataset: "sources.pedidos", column: "importe", synonyms: ["ventas"] }, origin: "user" as const,
  provider: null, model: null, author_id: "u-ana", author: "ana", reason: null, status: "draft" as const,
  decided_by: null, decided_at: null, decision_note: null, created_at: now, ...over,
});
const metricMine: Definition = { id: "d1", kind: "metric", name: "Ventas netas", state: "active", current_revision: 1, approved_revision: null,
  current: rev(), approved: null, updated_at: now };
const metricAi: Definition = { id: "d2", kind: "metric", name: "Total cobrado", state: "active", current_revision: 1, approved_revision: null,
  current: rev({ origin: "ai", model: "fake-1", author_id: null, author: "AI (fake-1)", status: "suggested" }), approved: null, updated_at: now };

let permissions: string[] = ["*"];
let userId = "u-root";
const posts: { url: string; body: unknown; params?: unknown }[] = [];

vi.mock("../../api/client", () => {
  const client = {
    get: (url: string) => {
      if (url === "/auth/me") return Promise.resolve({ data: { id: userId, username: "x", permissions } });
      if (url === "/ai/settings") return Promise.resolve({ data: { configured: true, model: "m" } });
      if (url.endsWith("/understand/datasets")) return Promise.resolve({ data: datasets });
      if (url.endsWith("/sources.pedidos/profile")) return Promise.resolve({ data: profile });
      if (url.endsWith("/profile")) return Promise.reject({ response: { status: 404, data: { detail: "not profiled" } } });
      if (url.endsWith("/understand/relationships")) return Promise.resolve({ data: [rel] });
      if (url.endsWith("/understand/dictionary"))
        return Promise.resolve({ data: { env: "dev", rows: [
          { dataset: "sources.pedidos", column: "pedido_id", type: "int64", role: "identifier", description: "Order number", description_status: "approved",
            classification: null, examples: [], null_rate: 0, distinct_count: 18532, rows: 18532, rules: [], relationships: [], definition_id: "c1", dataset_description: "" },
          { dataset: "sources.pedidos", column: "importe", type: "float64", role: "metric", description: "", description_status: "none",
            classification: null, examples: [], null_rate: 0, distinct_count: 4812, rows: 18532, rules: [], relationships: [], definition_id: null, dataset_description: "" },
          { dataset: "sources.pedidos", column: "fecha", type: "datetime64[ns]", role: "date", description: "", description_status: "none",
            classification: null, examples: [], null_rate: 0, distinct_count: 365, rows: 18532, rules: [], relationships: [], definition_id: null, dataset_description: "" },
          { dataset: "sources.pedidos", column: "canal", type: "object", role: "category", description: "", description_status: "none",
            classification: null, examples: ["web"], null_rate: 0, distinct_count: 1, rows: 18532, rules: [], relationships: [], definition_id: null, dataset_description: "" },
        ] } });
      if (url.endsWith("/semantic"))
        return Promise.resolve({ data: { objects: [metricMine, metricAi], ambiguous: {}, ambiguous_with_drafts: { ventas: ["Total facturado", "Ventas netas"] } } });
      if (url.endsWith("/understand/review")) return Promise.resolve({ data: { definitions: [metricMine, metricAi], relationships: [rel] } });
      return Promise.resolve({ data: {} });
    },
    post: (url: string, body: unknown, config?: { params?: unknown }) => {
      posts.push({ url, body, params: config?.params });
      if (url.endsWith("/semantic/export"))
        return Promise.resolve({ data: { applied: false, changes: [{ dataset: "sources.pedidos", what: "description of estado", before: null, after: "Payment state" }], notes: [] } });
      if (url.endsWith("/understand/suggest")) return Promise.resolve({ data: { model: "fake-1", definitions: [metricAi], relationships: [], dropped: ["metric 'X': no column"] } });
      return Promise.resolve({ data: { ...metricMine, id: "d9" } });
    },
    put: (url: string, body: unknown) => {
      posts.push({ url, body });
      return Promise.resolve({ data: metricMine });
    },
    delete: () => Promise.resolve({ data: {} }),
  };
  return { default: client, executionClient: client };
});

const { DataPage, UnderstandRedirect } = await import("./index");

/** A permitted button is enabled once the signed-in user has loaded. */
async function enabled(button: HTMLElement): Promise<HTMLElement> {
  await waitFor(() => expect((button as HTMLButtonElement).disabled).toBe(false));
  return button;
}

const renderAt = (path = "/p/demo/understand") =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          {/* Old UNDERSTAND addresses go through the redirect, so it is tested too. */}
          <Route path="/p/:projectId/understand" element={<UnderstandRedirect />} />
          <Route path="/p/:projectId/data/:tab" element={<DataPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );

beforeEach(() => {
  permissions = ["*"];
  userId = "u-root";
  posts.length = 0;
});

describe("DataPage (profile, relationships, metrics)", () => {
  it("shows the tables and the profile of the first profiled one", async () => {
    renderAt();
    const tables = await screen.findByRole("complementary", { name: "Tables" });
    expect(within(tables).getByText(/18,532 rows · profiled/)).toBeTruthy();
    expect(within(tables).getByText("Not profiled yet")).toBeTruthy();
    // The row stays short; the full reason is on its title.
    expect(within(tables).getByText("Not readable here").closest("button")?.getAttribute("title")).toMatch(/Delta table/);
    const section = await screen.findByRole("region", { name: "Profile of sources.pedidos" });
    expect(within(section).getAllByText("18,532").length).toBeGreaterThan(0);
    expect(within(section).getByText("Order number")).toBeTruthy();
    expect(within(section).getByText("Outliers")).toBeTruthy();
    expect(within(section).getByText("Constant")).toBeTruthy();
    expect(within(section).getByText(/12 rows repeat/)).toBeTruthy();
  });

  it("proposes a column description as a draft", async () => {
    renderAt();
    const section = await screen.findByRole("region", { name: "Profile of sources.pedidos" });
    fireEvent.click(within(section).getAllByRole("button", { name: "Add a description" })[0]);
    fireEvent.change(within(section).getByLabelText("Description of importe"), { target: { value: "Invoiced, tax included" } });
    fireEvent.click(within(section).getByRole("button", { name: "Save draft" }));
    await waitFor(() => expect(posts.some((p) => p.url.endsWith("/semantic"))).toBe(true));
    expect(posts.find((p) => p.url.endsWith("/semantic"))!.body).toEqual({
      kind: "column", name: "sources.pedidos.importe",
      body: { dataset: "sources.pedidos", column: "importe", description: "Invoiced, tax included" },
    });
  });

  it("lists relationships with their evidence and confirms one", async () => {
    renderAt("/p/demo/understand?tab=relationships");
    const card = await screen.findByRole("article", { name: "sources.pedidos.cliente_id → sources.clientes.id" });
    expect(within(card).getByText(/99.2%/)).toBeTruthy();
    expect(within(card).getByText("0.94")).toBeTruthy();
    fireEvent.click(await enabled(within(card).getByRole("button", { name: "Confirm" })));
    await waitFor(() => expect(posts.some((p) => p.url.endsWith("/relationships/r1/confirm"))).toBe(true));
  });

  it("does not let a viewer confirm", async () => {
    permissions = ["understand.read"];
    renderAt("/p/demo/understand?tab=relationships");
    const card = await screen.findByRole("article", { name: /cliente_id/ });
    expect((within(card).getByRole("button", { name: "Confirm" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("warns that a word means two metrics, and edits a metric with filters", async () => {
    renderAt("/p/demo/understand?tab=model&item=d1");
    expect(await screen.findByText(/"ventas" can mean Total facturado and Ventas netas/)).toBeTruthy();
    const form = await screen.findByRole("form", { name: "Ventas netas" });
    fireEvent.click(within(form).getByRole("button", { name: "Add a condition" }));
    fireEvent.change(within(form).getByLabelText("Column 1"), { target: { value: "canal" } });
    fireEvent.change(within(form).getByLabelText("Operator 1"), { target: { value: "!=" } });
    fireEvent.change(within(form).getByLabelText("Value 1"), { target: { value: "devuelto" } });
    fireEvent.click(await enabled(within(form).getByRole("button", { name: "Save draft" })));
    await waitFor(() => expect(posts.some((p) => p.url.endsWith("/semantic/d1"))).toBe(true));
    const body = (posts.find((p) => p.url.endsWith("/semantic/d1"))!.body as { body: Record<string, unknown> }).body;
    expect(body).toMatchObject({ aggregation: "sum", dataset: "sources.pedidos", column: "importe", synonyms: ["ventas"],
      filters: [{ column: "canal", op: "!=", value: "devuelto" }] });
  });

  it("gives a metric its date column, offering only columns that hold dates", async () => {
    renderAt("/p/demo/understand?tab=model&item=d1");
    const form = await screen.findByRole("form", { name: "Ventas netas" });
    const select = within(form).getByLabelText("Date column");
    expect(within(select).getAllByRole("option").map((o) => o.textContent)).toEqual(["No date", "fecha"]);
    fireEvent.change(select, { target: { value: "fecha" } });
    fireEvent.click(await enabled(within(form).getByRole("button", { name: "Save draft" })));
    await waitFor(() => expect(posts.some((p) => p.url.endsWith("/semantic/d1"))).toBe(true));
    const body = (posts.find((p) => p.url.endsWith("/semantic/d1"))!.body as { body: Record<string, unknown> }).body;
    expect(body.time_column).toBe("fecha");
  });

  it("reviews: the author cannot approve their own draft, an AI suggestion can be approved", async () => {
    permissions = ["understand.read", "semantic.approve"];
    userId = "u-ana";
    renderAt("/p/demo/understand?tab=review");
    expect(await screen.findByText(/You wrote it/)).toBeTruthy();
    const aiRow = screen.getByText("Total cobrado").closest("tr")!;
    expect(within(aiRow).getByText(/fake-1/)).toBeTruthy();
    fireEvent.click(await enabled(within(aiRow).getByRole("button", { name: "Approve" })));
    await waitFor(() => expect(posts.some((p) => p.url.endsWith("/semantic/d2/revisions/1/approve"))).toBe(true));
  });

  it("shows what an export would write before writing it", async () => {
    renderAt("/p/demo/understand?tab=review");
    const box = await screen.findByRole("region", { name: "Write approved definitions to the project" });
    fireEvent.click(await enabled(within(box).getByRole("button", { name: "Write approved definitions to the project" })));
    expect(await within(box).findByText(/description of estado/)).toBeTruthy();
    expect(posts.at(-1)!.params).toEqual({ dry_run: "true" });
    fireEvent.click(within(box).getByRole("button", { name: "Write to the project" }));
    await waitFor(() => expect(posts.at(-1)!.params).toEqual({ dry_run: "false" }));
  });

  it("asks the AI and says the proposals wait for review", async () => {
    renderAt();
    fireEvent.click(await enabled(await screen.findByRole("button", { name: "Suggest with AI" })));
    expect(await screen.findByText(/1 definition\(s\) and 0 relationship\(s\) proposed/)).toBeTruthy();
    expect(screen.getByText(/did not fit the data/)).toBeTruthy();
  });
});
