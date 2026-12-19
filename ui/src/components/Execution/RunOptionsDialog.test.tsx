import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { RunOptionsDialog } from "./RunOptionsDialog";

const open = (onRun = vi.fn()) => {
  render(<RunOptionsDialog type="ml" pipeline="silver.clean" env="dev" nodes={["silver.a", "silver.b"]} initialNode="silver.b" onRun={onRun} onCancel={() => {}} />);
  return onRun;
};

describe("RunOptionsDialog", () => {
  it("runs a scope from a node with parameters and a breakpoint", () => {
    const onRun = open();
    fireEvent.change(screen.getByLabelText("What to run"), { target: { value: "from" } });
    fireEvent.change(screen.getByLabelText(/Parameters/), { target: { value: '{"k": 1}' } });
    fireEvent.change(screen.getByLabelText(/Pause after/), { target: { value: "silver.b" } });
    fireEvent.click(screen.getByRole("button", { name: "Run in dev" }));
    expect(onRun).toHaveBeenCalledWith(
      expect.objectContaining({ scope: "from", node: "silver.b", hyperparams: { k: 1 }, pauseAfter: "silver.b", dryRun: false }),
    );
  });

  it("will not run with parameters that are not JSON", () => {
    const onRun = open();
    fireEvent.change(screen.getByLabelText(/Parameters/), { target: { value: "{oops" } });
    expect(screen.getByRole("button", { name: "Run in dev" })).toBeDisabled();
    expect(onRun).not.toHaveBeenCalled();
  });
});

describe("RunOptionsDialog by pipeline type", () => {
  const show = (props: Partial<React.ComponentProps<typeof RunOptionsDialog>>) => {
    const onRun = vi.fn();
    render(<RunOptionsDialog pipeline="p" env="dev" nodes={["a"]} onRun={onRun} onCancel={() => {}} {...props} />);
    return onRun;
  };

  it("asks for no dates or hyperparameters where there are none", () => {
    show({ type: "hybrid", requiresDates: false });
    expect(screen.queryByLabelText("From date")).toBeNull();
    expect(screen.queryByText(/Hyperparameters/)).toBeNull();
    expect(screen.getByText(/Runs in two phases/)).toBeInTheDocument();
  });

  it("offers each hyperparameter with its value and sends only what changed, keeping its type", () => {
    const onRun = show({ type: "ml", hyperparams: { max_depth: 6, method: "hist" } });
    expect(screen.getByLabelText("max_depth")).toHaveValue("6");
    fireEvent.change(screen.getByLabelText("max_depth"), { target: { value: "x" } });
    expect(screen.getByRole("button", { name: "Run in dev" })).toBeDisabled();
    fireEvent.change(screen.getByLabelText("max_depth"), { target: { value: "8" } });
    fireEvent.click(screen.getByRole("button", { name: "Run in dev" }));
    expect(onRun).toHaveBeenCalledWith(expect.objectContaining({ hyperparams: { max_depth: 8 } }));
  });

  it("can reuse the upstream pipelines that are up to date", () => {
    const onRun = show({ upstream: ["bronze", "silver"] });
    fireEvent.click(screen.getByLabelText(/Reuse upstream/));
    fireEvent.click(screen.getByRole("button", { name: "Run in dev" }));
    expect(onRun).toHaveBeenCalledWith(expect.objectContaining({ reuseUpstream: true }));
  });
});
