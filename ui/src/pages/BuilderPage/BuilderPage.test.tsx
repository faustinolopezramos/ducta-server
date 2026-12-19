import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

const now = new Date().toISOString();
let permissions: string[] = ["*"];
let state = "reviewed";
const posts: { url: string; body: unknown }[] = [];

const goal = () => ({
  id: "g1", project_id: "demo", request: "Orders per category", env: "dev", state, note: "1 node reviewed",
  person: { username: "ana" }, budget: {}, usage: { tasks: 6, model_calls: 2, tokens: 30, seconds: 3 },
  created_at: now, updated_at: now,
});
const status = () => ({
  goal: goal(),
  waiting_for: state === "intent_drafted" ? { gate: "intent_accepted", question: "Is this the result you want?", permission: "pipeline.write" } : state === "reviewed" ? { gate: "design_approved", question: "Do these steps build it the way you want?", permission: "pipeline.write" } : null,
  next_moves: [],
  running: false,
  tasks: [
    { id: "t1", move: "explore", specialist: "explorer", attempt: 1, outcome: "done", code_audit: { ok: true, problems: [] }, director_review: {}, feedback: [], model_calls: 0, tokens: 0, error: "", started_at: now, duration_ms: 5 },
    { id: "t2", move: "configure", specialist: "stage_configurator", attempt: 1, outcome: "rejected_by_code", code_audit: { ok: false, problems: ["example 'refunds': expected rows not produced"] }, director_review: {}, feedback: [], model_calls: 1, tokens: 10, error: "", started_at: now, duration_ms: 5 },
  ],
  artifacts: [
    { id: "a1", kind: "source_facts", sha: "x", created_at: now, body: { datasets: { source_data: { rows: 508, columns: [{ name: "category" }, { name: "amount" }] } } } },
    { id: "a2", kind: "stage_plan", sha: "y", created_at: now, body: { pipelines: { sales: { nodes: { by_category: { inputs: { orders: "source_data" }, outputs: ["gold.sales.by_category"], steps: [{ filter: "amount >= 0" }] } } } } } },
    { id: "a3", kind: "review", sha: "z", created_at: now, body: { cards: { by_category: { description: "One row per category", sentences: ["Keep the rows where amount >= 0."] } }, quality: { by_category: { checks: { empty_dataset: true, duplicates: {} } } } } },
  ],
  decisions: [],
});

let aiConfigured = true;
const TRIED = {
  ok: true, columns: ["category", "total"], rows: [{ category: "toys", total: 30 }], total: 1,
  sources: [{ dataset: "source_data", rows: 20000, total: 90000 }], sampled: true,
  steps: ["One row per category, with total."], assumptions: ["Repeated rows all count; no example has a repeated row."],
  concerns: ["category is empty in 1 row(s), and the result says it never is"],
};
let tried: Record<string, unknown> = TRIED;

vi.mock("../../api/client", () => {
  const client = {
    get: (url: string) => {
      if (url === "/auth/me") return Promise.resolve({ data: { id: "u", username: "ana", permissions } });
      if (url === "/ai/settings") return Promise.resolve({ data: { configured: aiConfigured, model: aiConfigured ? "qwen" : null } });
      if (url.endsWith("/goals")) return Promise.resolve({ data: [goal()] });
      if (url.endsWith("/goals/g1")) return Promise.resolve({ data: status() });
      if (url.endsWith("/sources")) return Promise.resolve({ data: [] });
      return Promise.resolve({ data: {} });
    },
    post: (url: string, body: unknown) => {
      posts.push({ url, body });
      if (url.endsWith("/stages/preview"))
        return Promise.resolve({ data: {
          input: { name: "orders", columns: ["category", "amount"], rows: [{ category: "toys", amount: -1 }], total: 508 },
          steps: [{ sentence: "Keep the rows where amount >= 0.", columns: ["category", "amount"], rows: [{ category: "toys", amount: 10 }], total: 498 }],
        } });
      if (url.endsWith("/try")) return Promise.resolve({ data: tried });
      if (url.endsWith("/goals")) return Promise.resolve({ data: { ...goal(), id: "g2", state: "new" } });
      if (url.includes("/gates/")) { state = "approved"; return Promise.resolve({ data: { goal: goal() } }); }
      return Promise.resolve({ data: {} });
    },
    delete: () => Promise.resolve({ data: {} }),
  };
  return { default: client, executionClient: client };
});

const { BuilderPage } = await import("./index");

const renderAt = (path = "/p/demo/build/g1") =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/p/:projectId/build" element={<BuilderPage />} />
          <Route path="/p/:projectId/build/:goalId" element={<BuilderPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );

beforeEach(() => {
  permissions = ["*"];
  state = "reviewed";
  posts.length = 0;
  aiConfigured = true;
  tried = TRIED;
});

describe("BuilderPage", () => {
  it("shows the journey, the steps in sentences with sample rows, and the gate", async () => {
    renderAt();
    // Said by the goal and by its row in the list, which follows it.
    expect(await screen.findAllByText("Ready for your review")).toHaveLength(2);
    expect(screen.getByRole("list", { name: "Journey" })).toBeTruthy();
    expect(screen.getByText("One row per category")).toBeTruthy();
    expect(await screen.findByText("498 rows")).toBeTruthy();
    expect(screen.getByText(/expected rows not produced/)).toBeTruthy();
    expect(screen.getByText("Your decision: Do these steps build it the way you want?")).toBeTruthy();
    expect(screen.getByText(/empty_dataset, duplicates/)).toBeTruthy();
  });

  it("approves a gate, and asks for a note to send back", async () => {
    renderAt();
    fireEvent.click(await screen.findByRole("button", { name: "Ask for changes" }));
    const send = screen.getByRole("button", { name: "Send back" }) as HTMLButtonElement;
    expect(send.disabled).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(posts.some((p) => p.url.endsWith("/gates/design_approved"))).toBe(true));
    expect(posts.find((p) => p.url.endsWith("/gates/design_approved"))!.body).toEqual({ decision: "approved", note: "" });
    // The approval is the go-ahead: the agents continue without a second click.
    await waitFor(() => expect(posts.some((p) => p.url.endsWith("/goals/g1/advance"))).toBe(true));
  });

  it("starts a goal from the result wanted and lets the agents begin", async () => {
    renderAt("/p/demo/build");
    fireEvent.change(await screen.findByLabelText("What result do you want?"), { target: { value: "Orders per category" } });
    fireEvent.click(screen.getByRole("button", { name: "Start" }));
    await waitFor(() => expect(posts.some((p) => p.url.endsWith("/goals/g2/advance"))).toBe(true));
    expect(posts[0]).toEqual({ url: "/projects/demo/goals", body: { request: "Orders per category", env: "dev" } });
  });

  it("shows the result wanted on the real rows before it is approved", async () => {
    state = "intent_drafted";
    renderAt();
    fireEvent.click(await screen.findByRole("button", { name: "Try with real data" }));
    const result = await screen.findByRole("region", { name: /On your real data/ });
    expect(result.textContent).toContain("toys");
    expect(result.textContent).toContain("20,000 of 90,000 rows of source_data");
    expect(result.textContent).toContain("category is empty in 1 row(s)");
    expect(result.textContent).toContain("Repeated rows all count");
    expect(posts.some((p) => p.url.includes("/gates/"))).toBe(false);
  });

  it("says why a result cannot be tried", async () => {
    state = "intent_drafted";
    tried = { ok: false, reason: "The examples do not say how to compute this result." };
    renderAt();
    fireEvent.click(await screen.findByRole("button", { name: "Try with real data" }));
    expect(await screen.findByText("The examples do not say how to compute this result.")).toBeTruthy();
  });

  it("arrives with the request written by another screen", async () => {
    renderAt("/p/demo/build?want=Revenue%20per%20store");
    expect(((await screen.findByLabelText("What result do you want?")) as HTMLTextAreaElement).value).toBe("Revenue per store");
  });

  it("says the agents need a model, and does not start without one", async () => {
    aiConfigured = false;
    renderAt("/p/demo/build");
    expect(await screen.findByText(/The agents need an AI model/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Choose a provider and model" }).getAttribute("href")).toBe("/workspace/settings/ai");
    fireEvent.change(screen.getByLabelText("What result do you want?"), { target: { value: "Orders per category" } });
    expect((screen.getByRole("button", { name: "Start" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("puts the decision under the design it decides on, before the sources, which stay folded to their size", async () => {
    renderAt();
    const gate = await screen.findByRole("heading", { name: /Your decision/ });
    const design = screen.getByRole("heading", { name: "The steps, node by node" });
    const sources = screen.getByRole("heading", { name: "Sources the agents read" });
    expect(design.compareDocumentPosition(gate) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(gate.compareDocumentPosition(sources) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    // Up top, only the way down to it.
    expect(screen.getByRole("link", { name: "Go to the decision" }).getAttribute("href")).toBe("#bld-gate");
    expect(screen.getByText(/508 rows · 2 columns/)).toBeTruthy();
  });

  it("offers the other ways to start until a goal is open", async () => {
    renderAt("/p/demo/build");
    expect(await screen.findByRole("heading", { name: "Other ways to start" })).toBeTruthy();
  });

  it("does not let a person without the gate's permission decide", async () => {
    permissions = ["pipeline.read", "ai.use"];
    renderAt();
    const approve = (await screen.findByRole("button", { name: "Approve" })) as HTMLButtonElement;
    await waitFor(() => expect(approve.disabled).toBe(true));
  });
});
