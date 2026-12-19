import { describe, expect, it } from "vitest";
import { isRailItemActive, navSections, railItems } from "./Sidebar";

const labels = (items: { label: string }[]) => items.map((i) => i.label);

describe("railItems", () => {
  it("Builder mode offers no code tools; Engineering mode keeps them", () => {
    expect(labels(railItems("batch", { mode: "builder" }))).not.toContain("Code");
    expect(labels(railItems("batch", { mode: "builder" }))).not.toContain("Git");
    expect(labels(railItems("batch", { mode: "builder" }))[1]).toBe("Build");
    expect(labels(railItems("batch", { mode: "engineering" }))).toContain("Code");
  });

  it("offers the six project sections, then tools, then settings", () => {
    expect(labels(railItems("batch"))).toEqual([
      "Projects",
      "Build",
      "Pipelines",
      "Data",
      "Analysis",
      "Runs",
      "Quality",
      "AI",
      "Code",
      "Git",
      "Settings",
    ]);
    expect(labels(railItems("batch", { hasModels: true }))).toEqual([
      "Projects",
      "Build",
      "Pipelines",
      "Data",
      "Analysis",
      "Runs",
      "Quality",
      "Models",
      "AI",
      "Code",
      "Git",
      "Settings",
    ]);
  });

  it("outside a project keeps every item in place, disabling the ones that need a project", () => {
    const items = railItems(null);
    expect(labels(items)).toEqual(labels(railItems("x")));
    const disabled = items.filter((i) => i.disabled).map((i) => i.label);
    expect(disabled).toEqual(["Build", "Pipelines", "Data", "Analysis", "Code", "Settings"]);
    // Without a project, AI still starts one.
    expect(items.find((i) => i.label === "AI")?.path).toBe("/ai/new");
    expect(items.find((i) => i.label === "Runs")?.path).toBe("/workspace/executions");
  });

  it("marks the section a page belongs to", () => {
    const items = railItems("batch", { hasModels: true });
    const active = (path: string) => items.filter((i) => isRailItemActive(i, path)).map((i) => i.label);
    expect(active("/projects")).toEqual(["Projects"]);
    expect(active("/p/batch")).toEqual(["Pipelines"]);
    expect(active("/p/batch/pipelines/silver.clean")).toEqual(["Pipelines"]);
    expect(active("/p/batch/datasets/raw.x")).toEqual(["Pipelines"]);
    expect(active("/p/batch/data/catalog")).toEqual(["Data"]);
    expect(active("/p/batch/data/connections")).toEqual(["Data"]);
    expect(active("/p/batch/schedules")).toEqual(["Runs"]);
    expect(active("/p/batch/runs/certificates")).toEqual(["Runs"]);
    expect(active("/p/batch/quality/intents")).toEqual(["Quality"]);
    expect(active("/p/batch/models")).toEqual(["Models"]);
    expect(active("/p/batch/settings/alerts")).toEqual(["Settings"]);
    expect(active("/p/batch/analysis/ask")).toEqual(["Analysis"]);
    expect(active("/workspace/executions")).toEqual(["Runs"]);
    expect(active("/workspace/certificates")).toEqual(["Runs"]);
    expect(active("/verify-certificate")).toEqual(["Runs"]);
    expect(active("/workspace/quality")).toEqual(["Quality"]);
    expect(active("/workspace/git")).toEqual(["Git"]);
    expect(active("/p/batch/ai/build")).toEqual(["AI"]);
    expect(active("/ai/new")).toEqual(["AI"]);
  });
});

describe("navSections", () => {
  it("gives the command menu the rail's sections and their tabs, with working paths", () => {
    const sections = navSections("batch");
    const byLabel = Object.fromEntries(sections.map((s) => [s.label, s.path]));
    expect(byLabel["Data › Connections"]).toBe("/p/batch/data/connections");
    expect(byLabel["Runs › Certificates"]).toBe("/p/batch/runs/certificates");
    expect(byLabel["Quality › Results wanted"]).toBe("/p/batch/quality/intents");
    expect(byLabel["Analysis › Ask"]).toBe("/p/batch/analysis/ask");
    expect(byLabel["Server settings › AI model"]).toBe("/workspace/settings/ai");
    expect(byLabel.Models).toBe("/p/batch/models");
  });
});
