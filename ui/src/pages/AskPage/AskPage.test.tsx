import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Answer, Conversation, Message } from "../../api/analystApi";

const now = new Date().toISOString();
const answered: Answer = {
  status: "answered",
  question: "¿Cuáles fueron mis cinco productos más vendidos este mes?",
  plan: { intent: "ranking", metrics: ["Unidades vendidas"], dimensions: ["Producto"], period: { relative: "this_month" }, limit: 5 },
  result: {
    columns: [{ name: "Producto", role: "dimension" }, { name: "Unidades vendidas", role: "metric", unit: "units" }],
    rows: [["Producto C", 412], ["Producto A", 355]],
    row_count: 2,
    truncated: false,
  },
  chart: { type: "bar", x: "Producto", series: ["Unidades vendidas"], horizontal: true },
  explanation: ["Unidades vendidas (units) = sum(sources.ventas.cantidad), approved revision 1."],
  summary: "Producto C fue el más vendido en noviembre.",
  metrics: [{ name: "Unidades vendidas", revision: 1, formula: "sum(sources.ventas.cantidad)", unit: "units" }],
  period: { start: "2026-11-01", end: "2026-11-30", label: "November 2026" },
  previous_period: null,
  filters: [],
  dimensions: ["Producto"],
  sources: [{ dataset: "sources.ventas", profiled_at: now }],
  query: { sql: 'SELECT "j1"."nombre" AS "Producto" … LIMIT 5', checks: ["one SELECT statement", "LIMIT 5"] },
  warnings: ["November 2026 is not over: it counts the data up to 2026-11-15."],
  duration_ms: 210,
  model: "claude-x",
  provider: "anthropic",
};
const clarify: Answer = {
  status: "clarify",
  question: "¿Cuáles fueron mis ventas?",
  clarify: { question: "'ventas' may mean Total facturado, Ventas netas. Which one?", options: ["Total facturado", "Ventas netas"] },
};
const unsupported: Answer = { status: "unsupported", question: "¿Margen?", reason: "No approved metric holds a cost." };
const msg = (number: number, answer: Answer): Message => ({
  id: `m${number}`, number, question: answer.question ?? "", status: answer.status, answer, audit_id: "a1", created_at: now,
});
const conversation: Conversation = {
  id: "c1", title: "¿Cuáles fueron mis cinco productos más vendidos este mes?", username: "vera", created_at: now, updated_at: now,
  messages: [msg(1, answered), msg(2, clarify), msg(3, unsupported)],
};

let permissions: string[] = ["*"];
const posts: { url: string; body: unknown }[] = [];
const deletes: string[] = [];

vi.mock("../../api/client", () => {
  const client = {
    get: (url: string) => {
      if (url === "/auth/me") return Promise.resolve({ data: { id: "u1", username: "vera", permissions } });
      if (url.endsWith("/analyst/vocabulary"))
        return Promise.resolve({ data: {
          metrics: [{ name: "Unidades vendidas", formula: "sum(sources.ventas.cantidad)", unit: "units", description: "", dated: true, synonyms: [] }],
          dimensions: [{ name: "Producto", dataset: "sources.productos", columns: ["nombre"] }],
          ambiguous: { ventas: ["Total facturado", "Ventas netas"] }, relationships: 1, datasets: ["sources.ventas"],
        } });
      if (url.endsWith("/analyst/conversations")) return Promise.resolve({ data: [{ ...conversation, messages: undefined }] });
      if (url.endsWith("/analyst/conversations/c1")) return Promise.resolve({ data: conversation });
      return Promise.resolve({ data: { id: "new", title: "", messages: [] } });
    },
    post: (url: string, body: unknown) => {
      posts.push({ url, body });
      if (url.endsWith("/analyst/conversations")) return Promise.resolve({ data: { id: "new", title: "", username: "vera", created_at: now, updated_at: now } });
      return Promise.resolve({ data: msg(9, answered) });
    },
    delete: (url: string) => {
      deletes.push(url);
      return Promise.resolve({ data: {} });
    },
  };
  return { default: client, executionClient: client };
});

const { AskPage } = await import("./index");

async function enabled(button: HTMLElement): Promise<HTMLElement> {
  await waitFor(() => expect((button as HTMLButtonElement).disabled).toBe(false));
  return button;
}

const renderAt = (path = "/p/demo/ask?c=c1") =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/p/:projectId/ask" element={<AskPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );

beforeEach(() => {
  permissions = ["*"];
  posts.length = 0;
  deletes.length = 0;
});

describe("AskPage", () => {
  it("shows an answer with its chart, what was used and how it was calculated", async () => {
    renderAt();
    const card = await screen.findByRole("article", { name: "Answer" });
    expect(within(card).getByText("Producto C fue el más vendido en noviembre.")).toBeTruthy();
    expect(within(card).getByRole("img", { name: /Bar chart of Unidades vendidas by Producto: Producto C 412/ })).toBeTruthy();
    const used = within(card).getByRole("list", { name: "What was used" });
    expect(within(used).getByText("November 2026")).toBeTruthy();
    expect(within(used).getByText("5")).toBeTruthy();
    expect(within(card).getByText(/is not over/)).toBeTruthy();
    expect(within(card).getByText(/approved revision 1/)).toBeTruthy();
    expect(within(card).getByText(/^SELECT .* LIMIT 5$/)).toBeTruthy();
    expect(within(within(card).getByRole("list", { name: "Checks the query passed" })).getByText("LIMIT 5")).toBeTruthy();
    expect(within(card).getByText(/Interpreted by claude-x \(anthropic\) · ran in 0.21 s/)).toBeTruthy();
    fireEvent.click(within(card).getByRole("button", { name: "Table" }));
    const table = within(card).getByRole("table");
    expect(within(table).getByText("Unidades vendidas (units)")).toBeTruthy();
    expect(within(table).getByText("412")).toBeTruthy();
  });

  it("asks back for an ambiguous word and answers with the choice", async () => {
    renderAt();
    const card = await screen.findByRole("article", { name: "Question back" });
    fireEvent.click(within(card).getByRole("button", { name: "Ventas netas" }));
    await waitFor(() => expect(posts.some((p) => p.url.endsWith("/conversations/c1/ask"))).toBe(true));
    expect(posts.find((p) => p.url.endsWith("/ask"))!.body).toEqual({ question: "¿Cuáles fueron mis ventas? — Ventas netas", env: "dev" });
  });

  it("says what is not defined and where to define it", async () => {
    renderAt();
    const card = await screen.findByRole("article", { name: "Not defined" });
    expect(within(card).getByText("No approved metric holds a cost.")).toBeTruthy();
    expect(within(card).getByRole("link", { name: "Define a metric in Data › Metrics" }).getAttribute("href")).toBe("/p/demo/data/metrics");
  });

  it("starts a conversation with the first question", async () => {
    renderAt("/p/demo/ask");
    fireEvent.change(screen.getByLabelText("Your question"), { target: { value: "¿Ingresos de octubre?" } });
    fireEvent.click(await enabled(screen.getByRole("button", { name: "Ask" })));
    await waitFor(() => expect(posts.some((p) => p.url.endsWith("/conversations/new/ask"))).toBe(true));
    expect(posts[0].url).toMatch(/\/analyst\/conversations$/);
    expect(posts[1].body).toEqual({ question: "¿Ingresos de octubre?", env: "dev" });
  });

  it("lists what it can answer, and the words that mean two metrics", async () => {
    renderAt();
    const knows = await screen.findByRole("complementary", { name: "What I can answer" });
    expect(await within(knows).findByText("Unidades vendidas")).toBeTruthy();
    expect(within(knows).getByText(/sum\(sources.ventas.cantidad\) · units · dated/)).toBeTruthy();
    expect(within(knows).getByText(/"ventas" means Total facturado, Ventas netas/)).toBeTruthy();
  });

  it("deletes a conversation", async () => {
    renderAt();
    const list = await screen.findByRole("complementary", { name: "Conversations" });
    fireEvent.click(await within(list).findByRole("button", { name: /Delete conversation/ }));
    await waitFor(() => expect(deletes).toEqual(["/projects/demo/analyst/conversations/c1"]));
  });

  it("offers asking only to who may ask", async () => {
    permissions = ["understand.read"];
    renderAt("/p/demo/ask");
    fireEvent.change(screen.getByLabelText("Your question"), { target: { value: "x" } });
    const button = screen.getByRole("button", { name: "Ask" }) as HTMLButtonElement;
    await waitFor(() => expect(button.title).toMatch(/analyst.ask/));
    expect(button.disabled).toBe(true);
    fireEvent.keyDown(screen.getByLabelText("Your question"), { key: "Enter" });
    await new Promise((r) => setTimeout(r, 20));
    expect(posts).toEqual([]); // Enter does not get round the permission
  });
});
