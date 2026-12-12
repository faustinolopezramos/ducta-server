import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

let configured = true;
let drafts: unknown[] = [];
let sources: unknown[] = [];
const createProject = vi.fn();

vi.mock("../../api/aiApi", () => ({
  useAISettings: () => ({ data: { configured, model: configured ? "claude-x" : null } }),
  useAIDrafts: () => ({ data: drafts, isLoading: false }),
}));
vi.mock("../../api/queries", () => ({
  useServerProjectPipelines: () => ({ data: { pipelines: { "silver.clean": {}, "bronze.ingest": {} } } }),
  useCreateServerProject: () => ({ mutate: createProject, isPending: false, isError: false }),
}));
vi.mock("../../api/sourcesApi", () => ({ useSources: () => ({ data: sources }) }));
vi.mock("../../api/intentsApi", () => ({ useCreateIntent: () => ({ mutate: vi.fn(), isPending: false, isError: false }) }));
// The dialog itself is tested on its own: here, only what the section opens it with.
vi.mock("../../components/AI/AIDraftDialog", () => ({
  AIDraftDialog: ({ mode, initialDraftId }: { mode: unknown; initialDraftId?: string }) => (
    <div data-testid="dialog">{JSON.stringify({ mode, initialDraftId })}</div>
  ),
  draftLabel: (d: { kind: string }) => `kind:${d.kind}`,
}));
vi.mock("../AskPage", () => ({ AskPage: () => <div>ask page</div> }));
vi.mock("../ProjectSettingsPage/AISettings", () => ({ AISettings: () => <div>ai settings</div> }));

const { AIPage, mlRequest } = await import("./index");
const { NewAIProject, projectSlug } = await import("./NewAIProject");

function Where() {
  const l = useLocation();
  return <span data-testid="where">{l.pathname + l.search}</span>;
}

const renderAt = (path: string) =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/p/:projectId/ai/:tab" element={<><AIPage /><Where /></>} />
        <Route path="/ai/new" element={<><NewAIProject /><Where /></>} />
        <Route path="*" element={<Where />} />
      </Routes>
    </MemoryRouter>,
  );

const dialogMode = () => JSON.parse(screen.getByTestId("dialog").textContent ?? "{}").mode;

beforeEach(() => {
  configured = true;
  drafts = [];
  sources = [];
  createProject.mockReset();
});

describe("AI › Build", () => {
  it("builds from a goal in Build, the one place for it", () => {
    renderAt("/p/demo/ai/build");
    fireEvent.click(screen.getByRole("button", { name: "Open Build" }));
    expect(screen.getByTestId("where").textContent).toBe("/p/demo/build");
  });

  it("takes an old link with a goal to Build, with the request written", () => {
    renderAt("/p/demo/ai/build?start=goal&goal=Revenue%20per%20store");
    expect(screen.getByTestId("where").textContent).toBe("/p/demo/build?want=Revenue+per+store");
  });

  it("asks the Architect for an ML pipeline when training a model", () => {
    renderAt("/p/demo/ai/build");
    fireEvent.click(screen.getByRole("button", { name: "Describe the model" }));
    const mode = dialogMode();
    expect(mode.scale).toBe("several");
    expect(mode.request).toMatch(/type: ml/);
  });

  it("starts from an intent, drafted by the model or written by hand", () => {
    renderAt("/p/demo/ai/build");
    fireEvent.click(screen.getByRole("button", { name: "Draft with AI" }));
    expect(dialogMode()).toEqual({ kind: "new", scale: "one" });
    fireEvent.click(screen.getByRole("button", { name: "Write it" }));
    expect(screen.getByRole("dialog", { name: "Write an intent" })).toBeTruthy();
  });

  it("opens what the new-project wizard asked for", () => {
    renderAt("/p/demo/ai/build?start=ml&goal=Predict%20fraud");
    expect(dialogMode().request.startsWith("Predict fraud")).toBe(true);
    expect(screen.getByTestId("where").textContent).toBe("/p/demo/ai/build");
  });

  it("starting from data lists the project's sources and leads to adding one", () => {
    sources = [{ id: "s1", name: "ventas_2026" }];
    renderAt("/p/demo/ai/build?start=source");
    const region = screen.getByRole("region", { name: "Start from your data" });
    fireEvent.click(within(region).getByRole("button", { name: "Design pipelines from it" }));
    expect(dialogMode().request).toMatch(/"ventas_2026"/);
    expect(within(region).getByRole("link", { name: "Add data" }).getAttribute("href")).toBe("/p/demo/data/sources?add=new");
  });

  it("reviews a chosen pipeline on its page", () => {
    renderAt("/p/demo/ai/build");
    fireEvent.change(screen.getByLabelText("Pipeline to review"), { target: { value: "silver.clean" } });
    fireEvent.click(screen.getByRole("button", { name: "Review" }));
    expect(screen.getByTestId("where").textContent).toBe("/p/demo/pipelines/silver.clean?review=1");
  });

  it("says when no model is configured, and where to choose one", () => {
    configured = false;
    renderAt("/p/demo/ai/build");
    expect(screen.getByRole("link", { name: "Choose a provider and model" }).getAttribute("href")).toBe("/p/demo/ai/settings");
    expect((screen.getByRole("button", { name: "Describe the model" }) as HTMLButtonElement).disabled).toBe(true);
  });
});

describe("AI › other tabs", () => {
  it("lists drafts and opens one", () => {
    drafts = [{ id: "d1", kind: "blueprint", request: "Revenue per store", model: "claude-x", created_at: new Date().toISOString(), ok: true, applied_at: null, files: [] }];
    renderAt("/p/demo/ai/drafts");
    fireEvent.click(screen.getByText("Revenue per store"));
    expect(JSON.parse(screen.getByTestId("dialog").textContent ?? "{}").initialDraftId).toBe("d1");
  });

  it("holds Ask and the provider's settings", () => {
    renderAt("/p/demo/ai/ask");
    expect(screen.getByText("ask page")).toBeTruthy();
  });

  it("sends an unknown tab to Build", () => {
    renderAt("/p/demo/ai/nope");
    expect(screen.getByTestId("where").textContent).toBe("/p/demo/ai/build");
  });
});

describe("New project with AI", () => {
  it("names the project from the goal and hands over to its AI section", () => {
    createProject.mockImplementation((_body, opts) => opts.onSuccess({ id: "fraud_detection" }));
    renderAt("/ai/new");
    fireEvent.click(screen.getByLabelText(/A model to train/));
    fireEvent.change(screen.getByLabelText(/What should the model predict/), {
      target: { value: "Fraud detection on card transactions" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create and continue" }));
    expect(createProject.mock.calls[0][0].name).toBe("fraud_detection_on_card");
    // The AI section opens the Architect on the goal, then clears ?start= from the address.
    expect(screen.getByTestId("where").textContent).toBe("/p/fraud_detection/ai/build");
    expect(dialogMode().request.startsWith("Fraud detection on card transactions")).toBe(true);
  });

  it("takes a goal to Build in the new project", () => {
    createProject.mockImplementation((_body, opts) => opts.onSuccess({ id: "revenue" }));
    renderAt("/ai/new");
    fireEvent.change(screen.getByLabelText(/What do you need/), { target: { value: "Revenue per store" } });
    fireEvent.click(screen.getByRole("button", { name: "Create and continue" }));
    expect(screen.getByTestId("where").textContent).toBe("/p/revenue/build?want=Revenue+per+store");
  });

  it("needs no goal to start from data", () => {
    renderAt("/ai/new");
    fireEvent.click(screen.getByLabelText(/Your data/));
    fireEvent.change(screen.getByLabelText("Project name"), { target: { value: "Ventas" } });
    expect((screen.getByRole("button", { name: "Create and continue" }) as HTMLButtonElement).disabled).toBe(false);
  });
});

describe("helpers", () => {
  it("makes a folder name the server accepts", () => {
    expect(projectSlug("Detección de fraude!")).toBe("deteccion_de_fraude");
  });
  it("asks for a whole ML pipeline", () => {
    expect(mlRequest("Predict churn")).toMatch(/^Predict churn .*baseline/);
  });
});
