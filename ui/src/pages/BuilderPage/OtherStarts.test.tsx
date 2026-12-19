import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

let configured = true;
let sources: unknown[] = [];

vi.mock("../../api/aiApi", () => ({
  useAISettings: () => ({ data: { configured, model: configured ? "claude-x" : null } }),
}));
vi.mock("../../api/sourcesApi", () => ({ useSources: () => ({ data: sources }) }));
vi.mock("../../api/intentsApi", () => ({ useCreateIntent: () => ({ mutate: vi.fn(), isPending: false, isError: false }) }));
// The dialog itself is tested on its own: here, only what it opens with.
vi.mock("../../components/AI/AIDraftDialog", () => ({
  AIDraftDialog: ({ mode }: { mode: unknown }) => <div data-testid="dialog">{JSON.stringify(mode)}</div>,
}));

const { OtherStarts } = await import("./OtherStarts");

function Where() {
  const l = useLocation();
  return <span data-testid="where">{l.pathname + l.search}</span>;
}
const renderAt = (path: string) =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/p/:projectId/build" element={<><OtherStarts projectId="demo" /><Where /></>} />
      </Routes>
    </MemoryRouter>,
  );
const dialogMode = () => JSON.parse(screen.getByTestId("dialog").textContent ?? "{}");

beforeEach(() => {
  configured = true;
  sources = [];
});

describe("Build › Other ways to start", () => {
  it("asks what to predict when training a model, with nothing filled in", () => {
    renderAt("/p/demo/build");
    fireEvent.click(screen.getByRole("button", { name: "Describe the ML model" }));
    expect(dialogMode()).toEqual({ kind: "new", scale: "several", trains: true });
  });

  it("starts from an intent, drafted by the model or written by hand", () => {
    renderAt("/p/demo/build");
    fireEvent.click(screen.getByRole("button", { name: "Draft with AI" }));
    expect(dialogMode()).toEqual({ kind: "new", scale: "one" });
    fireEvent.click(screen.getByRole("button", { name: "Write it" }));
    expect(screen.getByRole("dialog", { name: "Write a result wanted" })).toBeTruthy();
  });

  it("opens what another screen asked for, then clears it from the address", () => {
    renderAt("/p/demo/build?start=ml&goal=Predict%20fraud");
    expect(dialogMode()).toEqual({ kind: "new", scale: "several", trains: true, request: "Predict fraud" });
    expect(screen.getByTestId("where").textContent).toBe("/p/demo/build");
  });

  it("starting from data lists the project's sources and leads to adding one", () => {
    sources = [{ id: "s1", name: "ventas_2026" }];
    renderAt("/p/demo/build?start=source");
    const region = screen.getByRole("region", { name: "Your sources" });
    fireEvent.click(within(region).getByRole("button", { name: "Design pipelines from it" }));
    expect(dialogMode().request).toMatch(/"ventas_2026"/);
    expect(within(region).getByRole("link", { name: "Add data" }).getAttribute("href")).toBe("/p/demo/data/sources?add=new");
  });

  it("without a model, says why an action waits", () => {
    configured = false;
    renderAt("/p/demo/build");
    const train = screen.getByRole("button", { name: "Describe the ML model" }) as HTMLButtonElement;
    expect(train.disabled).toBe(true);
    expect(train.title).toMatch(/Needs an AI model/);
  });
});
