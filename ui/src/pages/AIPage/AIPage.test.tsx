import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

let configured = true;
let drafts: unknown[] = [];
const createProject = vi.fn();

vi.mock("../../api/aiApi", () => ({
  useAISettings: () => ({ data: { configured, model: configured ? "claude-x" : null } }),
  useAIDrafts: () => ({ data: drafts, isLoading: false }),
}));
vi.mock("../../api/queries", () => ({
  useServerProjectPipelines: () => ({ data: { pipelines: { "silver.clean": {}, "bronze.ingest": {} } } }),
  useCreateServerProject: () => ({ mutate: createProject, isPending: false, isError: false }),
}));
// The dialog itself is tested on its own: here, only what the section opens it with.
vi.mock("../../components/AI/AIDraftDialog", () => ({
  AIDraftDialog: ({ mode, initialDraftId }: { mode: unknown; initialDraftId?: string }) => (
    <div data-testid="dialog">{JSON.stringify({ mode, initialDraftId })}</div>
  ),
  draftLabel: (d: { kind: string }) => `kind:${d.kind}`,
}));

const { AIPage } = await import("./index");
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

beforeEach(() => {
  configured = true;
  drafts = [];
  createProject.mockReset();
});

describe("AI › Improve", () => {
  it("sends creating to Build, the one place for it, keeping what an old link asked for", () => {
    renderAt("/p/demo/ai/build");
    expect(screen.getByTestId("where").textContent).toBe("/p/demo/build");
    cleanup();
    renderAt("/p/demo/ai/build?start=goal&goal=Revenue%20per%20store");
    expect(screen.getByTestId("where").textContent).toBe("/p/demo/build?want=Revenue+per+store");
    cleanup();
    renderAt("/p/demo/ai/build?start=ml&goal=Predict%20fraud");
    expect(screen.getByTestId("where").textContent).toBe("/p/demo/build?start=ml&goal=Predict+fraud");
  });

  it("reviews a chosen pipeline on its page", () => {
    renderAt("/p/demo/ai/improve");
    expect(screen.getByRole("button", { name: "Review" }).title).toBe("Choose a pipeline first");
    fireEvent.change(screen.getByLabelText("Pipeline to review"), { target: { value: "silver.clean" } });
    fireEvent.click(screen.getByRole("button", { name: "Review" }));
    expect(screen.getByTestId("where").textContent).toBe("/p/demo/pipelines/silver.clean?review=1");
  });

  it("says when no model is configured, where to choose one, and why an action waits", () => {
    configured = false;
    renderAt("/p/demo/ai/improve");
    expect(screen.getByRole("link", { name: "Choose a provider and model" }).getAttribute("href")).toBe("/workspace/settings/ai");
    const write = screen.getByRole("button", { name: "Write descriptions" }) as HTMLButtonElement;
    expect(write.disabled).toBe(true);
    expect(write.title).toMatch(/Needs an AI model/);
  });
});

describe("AI › other tabs", () => {
  it("lists drafts and opens one", () => {
    drafts = [{ id: "d1", kind: "blueprint", request: "Revenue per store", model: "claude-x", created_at: new Date().toISOString(), ok: true, applied_at: null, files: [] }];
    renderAt("/p/demo/ai/drafts");
    fireEvent.click(screen.getByText("Revenue per store"));
    expect(JSON.parse(screen.getByTestId("dialog").textContent ?? "{}").initialDraftId).toBe("d1");
  });

  it("offers Improve and Drafts only: Ask is in Analysis, the AI model in Server settings", () => {
    renderAt("/p/demo/ai/improve");
    expect(screen.getAllByRole("tab").map((t) => t.textContent)).toEqual(["Improve", "Drafts"]);
  });

  it("sends an unknown tab to Improve", () => {
    renderAt("/p/demo/ai/nope");
    expect(screen.getByTestId("where").textContent).toBe("/p/demo/ai/improve");
  });
});

describe("New project with AI", () => {
  it("names the project from the goal and hands over to its Build", () => {
    createProject.mockImplementation((_body, opts) => opts.onSuccess({ id: "fraud_detection" }));
    renderAt("/ai/new");
    fireEvent.click(screen.getByLabelText(/An ML model to train/));
    fireEvent.change(screen.getByLabelText(/What should the ML model predict/), {
      target: { value: "Fraud detection on card transactions" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create and continue" }));
    expect(createProject.mock.calls[0][0].name).toBe("fraud_detection_on_card");
    // Build opens the Architect on the goal.
    expect(screen.getByTestId("where").textContent).toBe("/p/fraud_detection/build?start=ml&goal=Fraud+detection+on+card+transactions");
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
});
