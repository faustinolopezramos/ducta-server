import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

vi.mock("../ProjectSettingsPage/AISettings", () => ({ AISettings: () => <div>ai settings</div> }));
vi.mock("../ProjectSettingsPage/AboutPanel", () => ({ AboutPanel: () => <div>about panel</div> }));

const { ServerSettingsPage } = await import("./index");

function Where() {
  return <span data-testid="where">{useLocation().pathname}</span>;
}

const renderAt = (path: string) =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/workspace/settings/:tab" element={<><ServerSettingsPage /><Where /></>} />
      </Routes>
    </MemoryRouter>,
  );

describe("ServerSettingsPage", () => {
  it("holds the AI model and About, as tabs with their own addresses", () => {
    renderAt("/workspace/settings/ai");
    expect(screen.getByRole("heading", { level: 1, name: "Server settings" })).toBeTruthy();
    expect(screen.getByText("ai settings")).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "About" }));
    expect(screen.getByTestId("where").textContent).toBe("/workspace/settings/about");
    expect(screen.getByText("about panel")).toBeTruthy();
  });

  it("sends an unknown tab to the AI model", () => {
    renderAt("/workspace/settings/nope");
    expect(screen.getByTestId("where").textContent).toBe("/workspace/settings/ai");
  });
});
