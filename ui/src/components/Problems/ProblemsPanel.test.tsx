import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ProblemsPanel } from "./ProblemsPanel";

describe("ProblemsPanel", () => {
  it("says so when there is nothing wrong", () => {
    render(<ProblemsPanel problems={[]} />);
    expect(screen.getByRole("status")).toHaveTextContent(/No problems/);
  });

  it("shows where a problem is and offers its fix", () => {
    const onOpen = vi.fn();
    const onFix = vi.fn();
    const problem = {
      severity: "error" as const,
      message: "Unknown key 'descripton'",
      code: "unknown_key",
      source: "config",
      file: "pipelines/etl.yaml",
      line: 4,
      node: "etl.clean",
      fix: { label: "Replace 'descripton' with 'description'", replace: ["descripton", "description"] as [string, string] },
    };
    render(<ProblemsPanel problems={[problem]} onOpen={onOpen} onFix={onFix} />);
    expect(screen.getByText("pipelines/etl.yaml:4 · etl.clean")).toBeInTheDocument();
    fireEvent.click(screen.getByText("Unknown key 'descripton'"));
    expect(onOpen).toHaveBeenCalledWith(problem);
    fireEvent.click(screen.getByRole("button", { name: /Replace 'descripton'/ }));
    expect(onFix).toHaveBeenCalledWith(problem);
  });

  it("shows a problem two checks found once, naming both", () => {
    const base = { severity: "error" as const, message: "clean() is not defined in src/silver.py", code: "function_not_found", node: "silver.clean", pipeline: "silver" };
    render(<ProblemsPanel problems={[{ ...base, source: "preflight" }, { ...base, source: "code", file: "src/silver.py" }]} />);
    expect(screen.getAllByText(base.message)).toHaveLength(1);
    expect(screen.getByText("preflight · code")).toBeInTheDocument();
  });

  it("puts this pipeline's problems first and folds the rest of the project's", () => {
    const mine = { severity: "error" as const, message: "Mine", code: "x", source: "config", pipeline: "silver" };
    const other = { severity: "info" as const, message: "Theirs", code: "y", source: "governance", pipeline: "gold" };
    render(<ProblemsPanel problems={[other, mine]} isHere={(p) => p.pipeline === "silver"} />);
    expect(screen.getByText("Mine")).toBeInTheDocument();
    expect(screen.queryByText("Theirs")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /Elsewhere in the project · 1/ }));
    expect(screen.getByText("Theirs")).toBeInTheDocument();
  });
});
